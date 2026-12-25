import asyncio
import json
import os
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

import sift_eval
from sift_eval import InfraError, TargetOutput, TrialContext, run_suite
from sift_eval.adapters.trace_parsers import parse_agent_output
from sift_eval.cli import main
from sift_eval.models import CheckResult
from sift_eval.store import discover_runs, read_grade, read_trace_jsonl
from sift_eval.undecided import record_gaps


def _make_suite(tmp_path: Path, runner_code: str, *, timeout_secs: float = 10.0) -> Path:
    suite = tmp_path / "evals"
    (suite / "tasks").mkdir(parents=True)
    (suite / "configs").mkdir()
    (suite / "graders").mkdir()
    fx = tmp_path / "fixture"
    fx.mkdir()
    (fx / "a.txt").write_text("base\n")

    runner = suite / "run.py"
    runner.write_text(f"#!{sys.executable}\n{runner_code}\n")
    runner.chmod(runner.stat().st_mode | stat.S_IEXEC)

    (suite / "eval.toml").write_text(
        'name = "demo"\ndefault_config = "default"\ndefault_grader = "default"\n'
    )
    for number in (1, 2):
        (suite / "tasks" / f"t{number}.toml").write_text(
            f'name = "t{number}"\nprompt = "p{number}"\nworkspace = "{fx.as_posix()}"\n'
        )
    (suite / "configs" / "default.toml").write_text(
        f'name = "default"\nrunner = "../run.py"\ntimeout_secs = {timeout_secs}\ninherit_env = false\npassthrough_env = ["KEEP_ME"]\n'
    )
    (suite / "graders" / "default.toml").write_text(
        'name = "default"\n[[checks]]\nname = "out"\ntype = "output"\ncontains = "done"\n'
    )
    return suite


def test_exit_codes_diff_and_top_up(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("KEEP_ME", "yes")
    monkeypatch.setenv("DROP_ME", "no")

    # Writes a file, checks env filtering, exits 0 for t1 and 1 (agent_error) for t2
    code = (
        "import os, pathlib, sys\n"
        "assert os.environ.get('KEEP_ME') == 'yes'\n"
        "assert 'DROP_ME' not in os.environ\n"
        "pathlib.Path('edited.txt').write_text(os.environ['SIFT_TASK'])\n"
        "print('done')\n"
        "sys.exit(0 if os.environ['SIFT_TASK'] == 't1' else 1)\n"
    )
    suite = _make_suite(tmp_path, code)
    summary = run_suite(suite, n=2, grade="default")
    assert summary.executed == 4
    assert summary.ok == 2
    assert summary.agent_error == 2
    assert summary.infra_error == 0

    runs, _ = discover_runs(suite / "runs", "demo")
    t2_runs = [(d, r) for d, r in runs if r.task == "t2"]
    assert len(t2_runs) == 2
    for d, r in t2_runs:
        # Diff captured even on agent_error!
        assert "edited.txt" in r.workspace["changed_files"]["added"]
        assert (d / "diff.patch").is_file()
        # Graded as fail even though output check passed
        g = read_grade(d, "default")
        assert g is not None and g.verdict == "fail"

    # Top-up to n=2 again is a no-op
    summary2 = run_suite(suite, n=2)
    assert summary2.executed == 0


def test_an_unknown_name_says_what_it_is_and_is_still_a_key_error(tmp_path: Path):
    suite = _make_suite(tmp_path, "print('done')")

    with pytest.raises(KeyError):
        run_suite(suite, tasks=["nope"], n=1)

    with pytest.raises(KeyError):
        run_suite(suite, config="nope", n=1)


def test_a_run_records_what_a_gitignore_kept_out_of_the_diff(tmp_path: Path, capsys):
    code = (
        "import pathlib\n"
        "pathlib.Path('.gitignore').write_text('*.secret\\n')\n"
        "for number in range(25):\n"
        "    pathlib.Path(f'{number:02}.secret').write_text('hidden')\n"
        "print('done')\n"
    )
    suite = _make_suite(tmp_path, code)

    run_suite(suite, n=1, tasks=["t1"])

    ((trial_dir, run),), _ = discover_runs(suite / "runs", "demo")
    assert run.workspace["changed_files"]["added"] == [".gitignore"]
    # The count is whole; the list stops at 20 so that one build folder cannot fill run.json.
    assert run.workspace["ignored_paths_count"] == 25
    assert run.workspace["ignored_paths"] == [f"{number:02}.secret" for number in range(20)]
    assert "files left out of the diff by a .gitignore" in record_gaps(trial_dir, run)
    capsys.readouterr()
    assert main(["inspect", str(trial_dir)]) == 0
    assert "00.secret" in capsys.readouterr().out


def test_exit_75_does_not_count_toward_n(tmp_path: Path):
    suite = _make_suite(tmp_path, "import sys; print('rate limit', file=sys.stderr); sys.exit(75)")
    summary = run_suite(suite, tasks=["t1"], n=1, grade="default")
    assert summary.infra_error == 1
    assert summary.graded == 0
    runs, _ = discover_runs(suite / "runs", "demo")
    assert runs[0][1].status == "infra_error"
    assert runs[0][1].error == "rate limit"
    assert read_grade(runs[0][0], "default") is None

    # Because infra_error is excluded from -n counts, top-up to n=1 still schedules a run
    summary2 = run_suite(suite, tasks=["t1"], n=1)
    assert summary2.executed == 1


def test_async_targets_get_isolated_workspaces(tmp_path: Path):
    suite = _make_suite(tmp_path, "pass")
    seen_workspaces: list[Path] = []

    async def target(task: dict, ctx: TrialContext) -> TargetOutput:
        assert ctx.workspace is not None
        seen_workspaces.append(ctx.workspace)
        await asyncio.sleep(0.02)
        if task["name"] == "t2":
            raise InfraError("upstream down")
        return TargetOutput(output="done")

    summary = run_suite(suite, target=target, n=2, jobs=2, grade="default")
    assert len(set(seen_workspaces)) == len(seen_workspaces)
    assert summary.ok == 2
    assert summary.infra_error == 2


def test_a_python_targets_trial_saves_its_usage_trace_and_files(tmp_path: Path):
    suite = _make_suite(tmp_path, "pass")
    usage = {"input_tokens": 10, "output_tokens": 5, "cost_usd": 0.001}

    def target(task: dict, ctx: TrialContext) -> TargetOutput:
        assert ctx.workspace is not None
        (ctx.workspace / "py_out.txt").write_text("edited")
        ctx.trace.tool_call("c1", "write", {"file": "py_out.txt"}, turn=1)
        return TargetOutput(output="done", usage=usage, artifacts={"notes/plan.txt": "step 1"})

    summary = run_suite(suite, target=target, tasks=["t1"], n=1)

    rdir, rec = summary.runs[0]
    assert json.loads((rdir / "run.json").read_text())["usage"] == usage
    calls = [e for e in read_trace_jsonl(rdir / "trace.jsonl") if e["type"] == "tool_call"]
    assert [(c["name"], c["args"]) for c in calls] == [("write", {"file": "py_out.txt"})]
    assert (rdir / "artifacts" / "notes" / "plan.txt").read_text() == "step 1"
    assert rec.workspace is not None
    assert "py_out.txt" in rec.workspace["changed_files"]["added"]


def test_runner_timeout_keeps_diff(tmp_path: Path):
    code = (
        "import pathlib, time\n"
        "pathlib.Path('partial.txt').write_text('wip\\n')\n"
        "print('done', flush=True)\n"
        "time.sleep(5)\n"
    )
    suite = _make_suite(tmp_path, code, timeout_secs=0.3)
    summary = run_suite(suite, tasks=["t1"], n=1, grade="default")
    assert summary.executed == 1
    assert summary.agent_error == 1
    assert summary.ok == 0
    assert summary.infra_error == 0
    assert summary.graded == 1

    rdir, rec = summary.runs[0]
    assert rec.status == "agent_error"
    assert rec.timed_out is True
    # A later `sift grade` or report has only the saved record to go by.
    assert json.loads((rdir / "run.json").read_text())["timed_out"] is True
    assert rec.workspace is not None
    assert "partial.txt" in rec.workspace["changed_files"]["added"]
    assert (rdir / "diff.patch").is_file()
    g = read_grade(rdir, "default")
    assert g is not None and g.verdict == "fail"


def test_runner_round_robin_ordering_across_tasks(tmp_path: Path):
    order_log = tmp_path / "order.log"
    code = (
        "import os, pathlib\n"
        f"with open({str(order_log)!r}, 'a', encoding='utf-8') as f:\n"
        "    f.write(os.environ['SIFT_TASK'] + '\\n')\n"
        "print('done')\n"
    )
    suite = _make_suite(tmp_path, code)
    summary = run_suite(suite, n=3, jobs=1)
    assert summary.executed == 6
    assert summary.ok == 6
    recorded = order_log.read_text(encoding="utf-8").splitlines()
    assert recorded == ["t1", "t2", "t1", "t2", "t1", "t2"]


def test_runner_missing_binary_is_infra_error(tmp_path: Path):
    suite = _make_suite(tmp_path, "pass")
    (suite / "configs" / "default.toml").write_text(
        'name = "default"\nrunner = "./does-not-exist-runner"\ntimeout_secs = 5.0\n'
    )
    summary = run_suite(suite, tasks=["t1"], n=1, grade="default")
    assert summary.executed == 1
    assert summary.infra_error == 1
    assert summary.ok == 0
    assert summary.agent_error == 0
    assert summary.graded == 0

    rdir, rec = summary.runs[0]
    assert rec.status == "infra_error"
    assert rec.exit_code == 75
    assert rec.error
    assert read_grade(rdir, "default") is None


def test_no_ambient_env_leak_and_committed_diff(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("SIFT_WORKSPACE", "/ambient/leaked/workspace")
    monkeypatch.setenv("SIFT_PASSTHROUGH_ENV", "AMBIENT_LEAK")

    code = (
        "import os, pathlib, subprocess\n"
        "assert 'SIFT_PASSTHROUGH_ENV' not in os.environ\n"
        "if os.environ['SIFT_TASK'] == 'no_ws':\n"
        "    assert 'SIFT_WORKSPACE' not in os.environ\n"
        "else:\n"
        "    pathlib.Path('committed.txt').write_text('agent commit\\n')\n"
        "    subprocess.run(['git', 'add', 'committed.txt'], check=True)\n"
        "    subprocess.run(['git', 'commit', '-q', '--no-gpg-sign', '-m', 'agent'], check=True)\n"
        "    subprocess.run(['git', 'update-ref', '-d', 'refs/sift/baseline'], check=True)\n"
        "print('done')\n"
    )
    suite = _make_suite(tmp_path, code)
    (suite / "tasks" / "no_ws.toml").write_text('name = "no_ws"\nprompt = "p"\n')
    (suite / "configs" / "default.toml").write_text(
        'name = "default"\nrunner = "../run.py"\ntimeout_secs = 10.0\ninherit_env = true\n'
    )

    summary = run_suite(suite, tasks=["no_ws", "t1"], n=1)
    assert summary.executed == 2
    assert summary.ok == 2

    by_task = {rec.task: (rdir, rec) for rdir, rec in summary.runs}
    assert by_task["no_ws"][1].workspace is None
    t1_dir, t1_rec = by_task["t1"]
    assert t1_rec.workspace is not None
    assert "committed.txt" in t1_rec.workspace["changed_files"]["added"]
    assert (t1_dir / "diff.patch").is_file()


def test_runner_malformed_command_is_infra_error(tmp_path: Path):
    suite = _make_suite(tmp_path, "pass")
    (suite / "configs" / "default.toml").write_text(
        'name = "default"\nrunner = \'python -c "unterminated\'\ntimeout_secs = 5.0\n'
    )
    summary = run_suite(suite, tasks=["t1"], n=1, grade="default")
    assert summary.executed == 1
    assert summary.infra_error == 1
    assert summary.graded == 0
    _, rec = summary.runs[0]
    assert rec.status == "infra_error"
    assert rec.exit_code == 75
    assert rec.error


def test_an_agent_given_the_users_environment_commits_to_its_workspace(
    tmp_path: Path, monkeypatch
):
    """git sets GIT_DIR for a hook, so a sift started from one has it in its environment."""
    users_repository = tmp_path / "users"
    users_repository.mkdir()
    identity = ["-c", "user.name=user", "-c", "user.email=user@example.invalid"]
    commit = ["commit", "-q", "--no-gpg-sign", "--allow-empty", "-m"]
    subprocess.run(["git", "init", "-q"], cwd=users_repository, check=True)
    subprocess.run(["git", *identity, *commit, "mine"], cwd=users_repository, check=True)
    users_git = ["git", "--git-dir", str(users_repository / ".git")]
    commits_before = subprocess.check_output([*users_git, "rev-list", "--all"])
    monkeypatch.setenv("GIT_DIR", str(users_repository / ".git"))
    code = (
        "import pathlib, subprocess\n"
        "pathlib.Path('made.txt').write_text('made\\n')\n"
        "subprocess.run(['git', 'add', '-A'], check=True)\n"
        f"subprocess.run(['git', *{identity!r}, *{commit!r}, 'agent'], check=True)\n"
        "print('done')\n"
    )
    suite = _make_suite(tmp_path, code)
    (suite / "configs" / "default.toml").write_text(
        'name = "default"\nrunner = "../run.py"\ntimeout_secs = 10.0\ninherit_env = true\n'
    )

    summary = run_suite(suite, tasks=["t1"], n=1)

    assert subprocess.check_output([*users_git, "rev-list", "--all"]) == commits_before
    _, rec = summary.runs[0]
    assert rec.status == "ok"
    assert rec.workspace["changed_files"]["added"] == ["made.txt"]


def test_a_trial_is_told_it_works_in_its_workspace_not_where_sift_was_started(
    tmp_path: Path, monkeypatch
):
    """Some agent programs take their working folder from PWD, not from where they start."""
    started_from = tmp_path / "the-persons-project"
    started_from.mkdir()
    monkeypatch.chdir(started_from)
    monkeypatch.setenv("PWD", str(started_from))
    monkeypatch.setenv("OLDPWD", str(tmp_path))
    code = (
        "import json, os\n"
        "print(json.dumps({'pwd': os.environ.get('PWD'), 'cwd': os.getcwd(),"
        " 'oldpwd': os.environ.get('OLDPWD')}))\n"
    )
    suite = _make_suite(tmp_path, code)
    (suite / "configs" / "default.toml").write_text(
        'name = "default"\nrunner = "../run.py"\ninherit_env = true\n'
    )

    (trial_dir, _), = run_suite(suite, tasks=["t1"], n=1).runs

    seen = json.loads((trial_dir / "output.txt").read_text())
    # The workspace is gone by now, so the two are compared as paths.
    assert os.path.realpath(seen["pwd"]) == os.path.realpath(seen["cwd"])
    assert os.path.realpath(seen["pwd"]) != os.path.realpath(started_from)
    assert seen["oldpwd"] is None


def test_a_trial_that_worked_outside_its_workspace_is_flagged(tmp_path: Path):
    """What the tools of the four agent programs report when they write a file or run a
    command, as their parsers save it."""
    elsewhere = tmp_path / "the-persons-repository"
    code = (
        "import json, os, pathlib\n"
        "here = os.getcwd()\n"
        f"elsewhere = {str(elsewhere)!r}\n"
        "calls = [\n"
        "    ('edit', {'filePath': here + '/a.txt'}),\n"
        "    ('Write', {'file_path': 'notes/new.txt'}),\n"
        "    ('bash', {'command': 'cd ' + here + '/sub && ls; cd /tmp/../' + here}),\n"
        "    ('read', {'filePath': elsewhere + '/README.md'}),\n"
        "    ('edit', {'filePath': elsewhere + '/shop/app.py'}),\n"
        "    ('Write', {'file_path': '../../climbed-out.txt'}),\n"
        "    ('file_change', {'changes': [{'path': elsewhere + '/by-codex.py', 'kind': 'update'}]}),\n"
        "    ('apply_patch', {'patchText': '*** Begin Patch\\n*** Update File: ' + elsewhere + '/patched.py\\n'}),\n"
        "    ('bash', {'command': 'ls && cd \"' + elsewhere + '\" && git checkout other'}),\n"
        "]\n"
        "events = [{'type': 'tool_call', 'name': n, 'args': a, 'turn': i} for i, (n, a) in enumerate(calls)]\n"
        "trace = pathlib.Path(os.environ['SIFT_RUN_DIR']) / 'trace.jsonl'\n"
        "trace.write_text(''.join(json.dumps(e) + '\\n' for e in events))\n"
        "print('done')\n"
    )
    suite = _make_suite(tmp_path, code)
    # This runner writes the trace itself, and its config says so.
    config = suite / "configs" / "default.toml"
    config.write_text(config.read_text() + 'trace_parser = "none"\n')

    summary = run_suite(suite, tasks=["t1"], n=1)

    (trial_dir, rec), = summary.runs
    wrote, ran = rec.warnings
    for path in ("shop/app.py", "climbed-out.txt", "by-codex.py", "patched.py"):
        assert path in wrote
    # Reading elsewhere is not flagged, and neither is anything inside the workspace.
    assert "README.md" not in wrote and "a.txt" not in wrote and "new.txt" not in wrote
    assert str(elsewhere) in ran and "/sub" not in ran
    # The person is told once, with the trial to look at.
    (told,) = summary.warnings
    assert str(trial_dir) in told

    # A trial that stayed in its workspace says nothing.
    quiet = _make_suite(tmp_path / "quiet", "print('done')")
    assert run_suite(quiet, tasks=["t1"], n=1).warnings == []


def test_a_check_that_opts_out_of_the_configs_sandbox_is_named_once(tmp_path: Path, capsys):
    suite = _make_suite(tmp_path, "print('done')")
    wrapper = suite / "sandbox.py"
    wrapper.write_text(
        f"#!{sys.executable}\n"
        "import subprocess, sys\n"
        "raise SystemExit(subprocess.call(sys.argv[sys.argv.index('--') + 1:]))\n"
    )
    wrapper.chmod(wrapper.stat().st_mode | stat.S_IEXEC)
    config = suite / "configs" / "default.toml"
    config.write_text(config.read_text() + 'sandbox = "../sandbox.py"\n')
    grader = suite / "graders" / "default.toml"
    grader.write_text(
        grader.read_text()
        + '[[checks]]\nname = "on_host"\ntype = "exec"\ncmd = "true"\nuse_sandbox = false\n'
        + '[[checks]]\nname = "inside"\ntype = "exec"\ncmd = "true"\n'
    )

    summary = run_suite(suite, n=1)

    (warning,) = summary.warnings
    assert "on_host" in warning and "inside" not in warning
    assert "sandbox of default" in warning

    # The commands that run the checks say the same.
    for command in ("selfcheck", "grade"):
        capsys.readouterr()
        main([command, str(suite), "--json"])
        assert json.loads(capsys.readouterr().out)["warnings"] == [warning]


def test_hidden_tests_with_no_guard_in_the_grader_are_named_in_the_run_warning(tmp_path: Path):
    suite = _make_suite(tmp_path, "print('done')")
    (suite / "hidden").mkdir()
    (suite / "hidden" / "test_x.py").write_text("def test_x():\n    assert True\n")
    task = suite / "tasks" / "t1.toml"
    task.write_text(task.read_text() + 'overlay = "../hidden"\n')

    (warning,) = run_suite(suite, tasks=["t1"], n=1).warnings
    assert "t1" in warning and "overlay_guard" in warning

    grader = suite / "graders" / "default.toml"
    grader.write_text(grader.read_text() + '[[checks]]\nname = "hidden"\ntype = "overlay_guard"\n')
    (warning,) = run_suite(suite, tasks=["t1"], n=2).warnings
    assert "t1" in warning and "overlay_guard" not in warning


@pytest.mark.parametrize(("overlay", "guarded"), [("evals/hidden", True), ("hidden", False)])
def test_eval_guard_guards_only_hidden_tests_that_lie_in_the_eval_folder(
    tmp_path: Path, overlay: str, guarded: bool
):
    suite = _make_suite(tmp_path, "print('done')")
    (tmp_path / overlay).mkdir()
    (tmp_path / overlay / "test_x.py").write_text("def test_x():\n    assert True\n")
    task = suite / "tasks" / "t1.toml"
    task.write_text(task.read_text() + f'overlay = "{(tmp_path / overlay).as_posix()}"\n')
    grader = suite / "graders" / "default.toml"
    grader.write_text(grader.read_text() + '[[checks]]\nname = "guard"\ntype = "eval_guard"\n')

    (warning,) = run_suite(suite, tasks=["t1"], n=1).warnings

    assert "t1" in warning
    assert ("overlay_guard" not in warning) == guarded


def test_workspaces_made_next_to_the_eval_are_warned_about(tmp_path: Path, monkeypatch):
    suite = _make_suite(tmp_path / "project", "print('done')")
    near = tmp_path / "project" / "tmp"
    near.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(near))

    summary = run_suite(suite, tasks=["t1"], n=1)

    (warning,) = summary.warnings
    assert str(near.resolve()) in warning and "TMPDIR" in warning
    # run.json says where the agent worked, so a later check can place a relative path.
    ((_, rec),) = summary.runs
    assert Path(rec.workspace["path"]).parent == near.resolve()
    # And where the eval folder was, which can move before the trial is graded.
    ((trial_dir, _),) = summary.runs
    saved = json.loads((trial_dir / "run.json").read_text(encoding="utf-8"))
    assert saved["suite_dir"] == str(suite.resolve())

    # A sandbox decides what the agent can list.
    sandbox = suite / "sandbox.py"
    sandbox.write_text(
        f"#!{sys.executable}\nimport subprocess, sys\n"
        "sys.exit(subprocess.call(sys.argv[sys.argv.index('--') + 1:]))\n"
    )
    sandbox.chmod(sandbox.stat().st_mode | stat.S_IEXEC)
    config = suite / "configs" / "default.toml"
    unsandboxed = config.read_text()
    config.write_text(unsandboxed + 'sandbox = "../sandbox.py"\n')
    assert run_suite(suite, tasks=["t1"], n=1).warnings == []
    config.write_text(unsandboxed)

    # A folder that holds everything a person has says nothing about this eval.
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "project")
    assert run_suite(suite, tasks=["t1"], n=2).warnings == []

    def no_home():
        raise RuntimeError("Could not determine home directory.")

    # A container can have neither HOME nor a password entry.
    monkeypatch.setattr(Path, "home", no_home)
    (warning,) = run_suite(suite, tasks=["t1"], n=3).warnings
    assert str(near.resolve()) in warning

    monkeypatch.undo()
    assert run_suite(suite, tasks=["t1"], n=4).warnings == []


def test_a_trial_started_from_an_agent_session_does_not_get_that_sessions_variables(
    tmp_path: Path, monkeypatch
):
    """A Claude Code session exports its ids, task list and message channel to its shell."""
    for name in [name for name in os.environ if name.startswith(("CLAUDE", "GIT_"))]:
        monkeypatch.delenv(name)
    of_the_session = {
        "CLAUDECODE": "1",
        "CLAUDE_CODE_SESSION_ID": "caller",
        "CLAUDE_CODE_TASK_LIST_ID": "callers-list",
        "CLAUDE_CODE_MESSAGING_SOCKET": "/run/caller.sock",
        "CLAUDE_CODE_MESSAGING_TOKEN": "secret",
        "CLAUDE_CODE_CHILD_SESSION": "1",
        "CLAUDE_EFFORT": "max",
    }
    set_by_the_person = {
        "CLAUDE_CODE_OAUTH_TOKEN": "login",
        "CLAUDE_CODE_USE_BEDROCK": "1",
        "CLAUDE_CONFIG_DIR": str(tmp_path / "config"),
        "ANTHROPIC_API_KEY": "key",
    }
    for name, value in {**of_the_session, **set_by_the_person}.items():
        monkeypatch.setenv(name, value)
    code = (
        "import json, os\n"
        "print(json.dumps({n: v for n, v in os.environ.items()"
        " if n.startswith(('CLAUDE', 'ANTHROPIC'))}))\n"
    )
    suite = _make_suite(tmp_path, code)
    config_file = suite / "configs" / "default.toml"
    config_file.write_text('name = "default"\nrunner = "../run.py"\ninherit_env = true\n')

    (trial_dir, rec), = run_suite(suite, tasks=["t1"], n=1).runs

    assert json.loads((trial_dir / "output.txt").read_text()) == set_by_the_person
    # The record names what was kept out and holds none of the values.
    assert rec.env_kept_out == sorted(of_the_session)
    assert "secret" not in (trial_dir / "run.json").read_text()

    # A name the config sets itself is the config's, and nothing was kept out for it.
    config_file.write_text(
        config_file.read_text() + '[env]\nCLAUDE_CODE_TASK_LIST_ID = "the-evals-own"\n'
    )
    (trial_dir, rec), = run_suite(suite, tasks=["t2"], n=1).runs
    seen = json.loads((trial_dir / "output.txt").read_text())
    assert seen["CLAUDE_CODE_TASK_LIST_ID"] == "the-evals-own"
    assert "CLAUDE_CODE_TASK_LIST_ID" not in rec.env_kept_out


def test_agent_env_is_recorded_only_where_sift_knows_what_the_agent_got(
    tmp_path: Path, monkeypatch, capsys
):
    for name in [n for n in os.environ if n.startswith(("CLAUDE", "ANTHROPIC_", "CODEX_", "OPENAI_"))]:
        monkeypatch.delenv(name)
    monkeypatch.setenv("CLAUDE_CODE_ENABLE_TODO_TOOLS", "1")
    code = (
        "import json, os, pathlib\n"
        "if os.environ.get('CODEX_HOME'):\n"
        "    raise SystemExit(75)\n"
        # A runner that dropped nothing may say so with null.
        "pathlib.Path(os.environ['SIFT_RUN_DIR'], 'agent.json').write_text(\n"
        "    json.dumps({'program': 'x', 'env_kept_out': None}))\n"
        "print('done')\n"
    )
    suite = _make_suite(tmp_path, code)
    config_file = suite / "configs" / "default.toml"
    config_file.write_text('name = "default"\nrunner = "../run.py"\ninherit_env = true\n')

    (_, rec), = run_suite(suite, tasks=["t1"], n=1).runs
    assert rec.status == "ok"
    assert rec.agent_env == ["CLAUDE_CODE_ENABLE_TODO_TOOLS"]

    # A trial sift could not start ran no agent, so its variables are no second set.
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    (_, not_started), = run_suite(suite, tasks=["t2"], n=1).runs
    assert not_started.status == "infra_error"
    monkeypatch.delenv("CODEX_HOME")
    capsys.readouterr()
    main(["report", str(suite), "--json"])
    assert json.loads(capsys.readouterr().out)["configs"]["default"]["agent_env"] == [
        {"names": ["CLAUDE_CODE_ENABLE_TODO_TOOLS"], "trials": 1}
    ]

    # A sandbox wrapper decides what crosses into it: Docker's forwards no such variable.
    wrapper = suite / "sandbox.py"
    wrapper.write_text(
        f"#!{sys.executable}\n"
        "import subprocess, sys\n"
        # Windows starts no .py file by itself.
        "raise SystemExit(subprocess.call([sys.executable, *sys.argv[sys.argv.index('--') + 1:]]))\n"
    )
    wrapper.chmod(wrapper.stat().st_mode | stat.S_IEXEC)
    config_file.write_text(config_file.read_text() + 'sandbox = "../sandbox.py"\n')
    # The trial that did not start does not count toward n.
    (_, in_a_sandbox), = run_suite(suite, tasks=["t2"], n=1).runs
    assert in_a_sandbox.status == "ok"
    assert in_a_sandbox.agent_env is None


_PRICES = "[prices]\ninput = 2.0\noutput = 10.0\ncached_input = 0.5\ncache_write = 2.5\n"


def test_a_configs_prices_give_a_cost_to_a_trial_whose_program_printed_none(tmp_path: Path):
    """Codex prints token counts and no cost, so its trials had no cost, a `max_cost_usd`
    limit never applied to them, and their config had no cost per solved task."""
    printed = {
        "type": "turn.completed",
        # Codex's input_tokens holds the cached part.
        "usage": {"input_tokens": 1_000_000, "cached_input_tokens": 400_000, "output_tokens": 100_000},
    }
    suite = _make_suite(tmp_path, f"print({json.dumps(json.dumps(printed))})")
    config = suite / "configs" / "default.toml"
    plain = 'name = "default"\nrunner = "../run.py"\ntrace_parser = "codex"\n'

    config.write_text(plain)
    (_, without_prices), = run_suite(suite, tasks=["t1"], n=1).runs
    assert "cost_usd" not in without_prices.usage

    config.write_text(plain + _PRICES)
    (_, priced), = run_suite(suite, tasks=["t1"], n=2).runs
    # 600,000 fresh input at 2.0, 400,000 cached at 0.5 and 100,000 output at 10.0.
    assert priced.usage["cost_usd"] == pytest.approx(1.2 + 0.2 + 1.0)
    assert priced.usage["cost_from"] == "prices"
    # Prices change what a trial cost and not what produced it.
    assert priced.agent_id == without_prices.agent_id
    assert priced.config_snapshot["prices"]["cached_input"] == 0.5


@pytest.mark.parametrize(
    ("cache_prices", "cost"),
    # 500,000 fresh input and 100,000 output cost 1.0 each at 2.0 and 10.0.
    [("cache_write = 4.0\n", 1.0 + 0.8 + 0.4 + 1.0), ("", 1.0 + 0.8 + 0.2 + 1.0)],
    ids=["cache-write-priced", "both-cache-prices-fall-back-to-input"],
)
def test_cached_and_cache_written_tokens_are_priced_apart_from_fresh_input(
    tmp_path: Path, cache_prices: str, cost: float
):
    printed = {
        "type": "turn.completed",
        "usage": {
            "input_tokens": 1_000_000,
            "cached_input_tokens": 400_000,
            "cache_write_input_tokens": 100_000,
            "output_tokens": 100_000,
        },
    }
    suite = _make_suite(tmp_path, f"print({json.dumps(json.dumps(printed))})")
    (suite / "configs" / "default.toml").write_text(
        'name = "default"\nrunner = "../run.py"\ntrace_parser = "codex"\n'
        "[prices]\ninput = 2.0\noutput = 10.0\n" + cache_prices
    )

    (_, rec), = run_suite(suite, tasks=["t1"], n=1).runs

    assert rec.usage["cost_usd"] == pytest.approx(cost)


@pytest.mark.parametrize(
    ("printed_cost", "saved_cost", "cost_from"),
    # opencode, and pi for a model it has no price for, print 0 beside real token counts.
    [(9.0, 9.0, None), (0, 2.0 + 1.0, "prices")],
    ids=["a-printed-cost-is-kept", "a-printed-zero-is-not-a-cost"],
)
def test_prices_apply_only_where_the_program_printed_no_cost(
    tmp_path: Path, printed_cost: float, saved_cost: float, cost_from: str | None
):
    printed = {
        "type": "result",
        "total_cost_usd": printed_cost,
        "usage": {"input_tokens": 1_000_000, "output_tokens": 100_000},
    }
    suite = _make_suite(tmp_path, f"print({json.dumps(json.dumps(printed))})")
    (suite / "configs" / "default.toml").write_text(
        'name = "default"\nrunner = "../run.py"\ntrace_parser = "claude"\n' + _PRICES
    )

    (_, rec), = run_suite(suite, tasks=["t1"], n=1).runs

    assert rec.usage["cost_usd"] == pytest.approx(saved_cost)
    assert rec.usage.get("cost_from") == cost_from


def test_usage_without_a_token_count_gets_no_cost(tmp_path: Path):
    """A cost of 0 there would read as a free trial."""
    suite = _make_suite(
        tmp_path,
        "import json, os, pathlib\n"
        "pathlib.Path(os.environ['SIFT_RUN_DIR'], 'usage.json')"
        ".write_text(json.dumps({'prompt_tokens': 1000000}))",
    )
    (suite / "configs" / "default.toml").write_text(
        'name = "default"\nrunner = "../run.py"\ntrace_parser = "none"\n' + _PRICES
    )

    (_, rec), = run_suite(suite, tasks=["t1"], n=1).runs

    assert rec.usage == {"prompt_tokens": 1000000}


def test_a_trial_run_with_another_model_gets_a_warning_and_no_cost(tmp_path: Path):
    """`sift run --model` compares models on one config, and its one price table is
    right for at most one of them."""
    printed = {"type": "turn.completed", "usage": {"input_tokens": 1000, "output_tokens": 10}}
    suite = _make_suite(tmp_path, f"print({json.dumps(json.dumps(printed))})")
    config = suite / "configs" / "default.toml"
    plain = 'name = "default"\nrunner = "../run.py"\ntrace_parser = "codex"\nmodel = "cheap"\n'

    config.write_text(plain)
    (_, without_prices), = run_suite(suite, tasks=["t2"], n=1, models=["dear"]).runs
    config.write_text(plain + _PRICES)
    by_model = {
        rec.model: rec for _, rec in run_suite(suite, tasks=["t1"], n=1, models=["cheap", "dear"]).runs
    }

    assert "cost_usd" in by_model["cheap"].usage
    assert "cost_usd" not in by_model["dear"].usage
    assert len(by_model["dear"].warnings) == len(without_prices.warnings) + 1


@pytest.mark.parametrize(
    "prices",
    [
        "[prices]\ninput = 2.0\n",
        "[prices]\ninput = 2.0\noutput = -1\n",
        '[prices]\ninput = "2"\noutput = 10\n',
        "[prices]\ninput = 2.0\noutput = 10.0\nreasoning = 3.0\n",
        "[prices]\ninput = inf\noutput = 10.0\n",
        "[prices]\ninput = nan\noutput = 10.0\n",
        f"[prices]\ninput = 1{'0' * 400}\noutput = 10.0\n",
    ],
    ids=["no-output", "negative", "text", "unknown-key", "inf", "nan", "too-large"],
)
def test_a_price_table_that_cannot_be_applied_is_refused(tmp_path: Path, prices: str):
    suite = _make_suite(tmp_path, "print('done')")
    (suite / "configs" / "default.toml").write_text('name = "default"\nrunner = "../run.py"\n' + prices)

    with pytest.raises(ValueError, match="prices"):
        run_suite(suite, tasks=["t1"], n=1)


def test_a_trial_leaves_nothing_in_the_temp_folder(tmp_path: Path, monkeypatch):
    temp_folder = tmp_path / "temp"
    temp_folder.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(temp_folder))
    suite = _make_suite(tmp_path, "print('done')\n")

    summary = run_suite(suite, tasks=["t1"], n=1, grade="default")

    assert summary.ok == 1
    assert list(temp_folder.iterdir()) == []


@pytest.mark.skipif(os.name == "nt", reason="Windows has no FIFO")
def test_a_diff_that_cannot_be_read_is_an_agent_error(tmp_path: Path, monkeypatch):
    # git waits for a writer on a FIFO it takes for a file, so the capture runs out of time.
    monkeypatch.setattr("sift_eval.workspace._CAPTURE_TIMEOUT_SECS", 1.0)
    code = (
        "import os\n"
        "os.mkfifo('.gitignore')\n"
        "print('done')\n"
    )
    suite = _make_suite(tmp_path, code)
    summary = run_suite(suite, tasks=["t1"], n=1, grade="default")
    assert summary.executed == 1
    assert summary.agent_error == 1
    assert summary.ok == 0
    assert summary.infra_error == 0
    assert summary.graded == 1

    rdir, rec = summary.runs[0]
    assert (rdir / "run.json").is_file()
    assert rec.status == "agent_error"
    assert rec.error
    assert rec.workspace is not None
    assert rec.workspace["changed_files"] == {"added": [], "modified": [], "deleted": []}
    assert rec.workspace["has_diff"] is False
    assert rec.workspace["diff_capture_failed"] is True

    g = read_grade(rdir, "default")
    assert g is not None and g.verdict == "fail"


def test_run_suite_config_kwarg_and_mutual_exclusion(tmp_path: Path):
    suite = _make_suite(tmp_path, "pass")

    def target(_task: dict, _ctx: TrialContext) -> str:
        return "done"

    # Not the suite's default config, so ignoring the argument would show.
    summary = run_suite(suite, target=target, config="other", tasks=["t1"], n=1)
    assert summary.runs[0][1].config == "other"

    with pytest.raises(ValueError, match="either 'config' or 'configs'"):
        run_suite(suite, target=target, config="default", configs=["default"], tasks=["t1"], n=1)


def test_env_secrets_are_not_saved(tmp_path: Path):
    secret = "sk-super-secret-value-999"
    code = (
        "import json, os\n"
        f"assert os.environ.get('API_SECRET') == {secret!r}\n"
        "cfg_json = os.environ['SIFT_CONFIG_JSON']\n"
        f"assert {secret!r} not in cfg_json\n"
        "cfg = json.loads(cfg_json)\n"
        "assert 'env' not in cfg\n"
        "assert cfg['env_keys'] == ['API_SECRET']\n"
        "print('done')\n"
    )
    suite = _make_suite(tmp_path, code)
    (suite / "configs" / "default.toml").write_text(
        'name = "default"\n'
        'runner = "../run.py"\n'
        "timeout_secs = 10.0\n"
        "inherit_env = false\n\n"
        "[env]\n"
        f'API_SECRET = "{secret}"\n'
    )

    summary = run_suite(suite, tasks=["t1"], n=1, grade="default")
    assert summary.executed == 1
    assert summary.ok == 1

    rdir, rec = summary.runs[0]
    run_json_text = (rdir / "run.json").read_text(encoding="utf-8")
    assert secret not in run_json_text
    assert "env" not in rec.config_snapshot
    assert rec.config_snapshot["env_keys"] == ["API_SECRET"]

    # Python in-process targets also receive redacted ctx.config
    seen_cfg: dict = {}

    def py_target(_task: dict, ctx: TrialContext) -> str:
        seen_cfg.update(ctx.config)
        return "done"

    summary_py = run_suite(suite, target=py_target, tasks=["t2"], n=1)
    assert summary_py.ok == 1
    assert "env" not in seen_cfg
    assert seen_cfg["env_keys"] == ["API_SECRET"]
    assert secret not in (summary_py.runs[0][0] / "run.json").read_text(encoding="utf-8")


def test_a_program_that_failed_before_any_model_call_is_not_the_agents_failure(tmp_path: Path):
    # Real output of opencode 1.18.33 whose saved login could not be renewed.
    no_login = {"name": "UnknownError", "data": {"message": "Token refresh failed: 401"}}
    error_only = json.dumps({"type": "error", "sessionID": "ses_1", "error": no_login})
    suite = _make_suite(tmp_path, f"print({error_only!r})\nraise SystemExit(1)")
    config = suite / "configs" / "default.toml"
    config.write_text(config.read_text() + 'trace_parser = "opencode"\n')

    summary = run_suite(suite, tasks=["t1"], n=1)

    (_, never_started), = summary.runs
    assert never_started.status == "infra_error"
    assert "before any model call" in never_started.error
    assert summary.infra_error == 1 and summary.agent_error == 0

    # The same exit code after the agent had worked is the agent's failure. This output
    # is a real opencode session with tool calls.
    worked = (Path(__file__).parent / "fixtures" / "opencode_stream.jsonl").read_text("utf-8")
    (suite / "run.py").write_text(
        f"#!{sys.executable}\nimport sys\nsys.stdout.write({worked!r})\nraise SystemExit(1)\n"
    )
    (_, failed_at_work), = run_suite(suite, tasks=["t2"], n=1).runs
    assert failed_at_work.status == "agent_error"

    # So is one that changed the workspace, whatever its output says.
    (suite / "run.py").write_text(
        f"#!{sys.executable}\nimport pathlib\npathlib.Path('made.txt').write_text('x')\n"
        f"print({error_only!r})\nraise SystemExit(1)\n"
    )
    # n stays 1: the trial that never started does not count towards it, so it is run again.
    (_, left_a_diff), = run_suite(suite, tasks=["t1"], n=1).runs
    assert left_a_diff.status == "agent_error"

    # With no parser to read the output, nothing is known about it.
    (suite / "run.py").write_text(f"#!{sys.executable}\nprint({error_only!r})\nraise SystemExit(1)\n")
    config.write_text(config.read_text().replace('"opencode"', '"none"'))
    (_, unread), = run_suite(suite, tasks=["t2"], n=2).runs
    assert unread.status == "agent_error"


@pytest.mark.parametrize("program", ["opencode", "pi"])
def test_a_trial_cut_off_at_the_output_token_limit_says_so(tmp_path: Path, program: str):
    """Both programs exit 0 then. Six real opencode trials that ended this way read like
    wrong answers: nothing in their records said the model had run out of tokens."""

    def reply(reason: str) -> dict:
        if program == "opencode":
            tokens = {"input": 2383, "output": 0, "reasoning": 32000}
            return {"type": "step_finish", "part": {"reason": reason, "tokens": tokens}}
        message = {"role": "assistant", "content": [], "usage": {"output": 32000}}
        return {"type": "message_end", "message": {**message, "stopReason": reason}}

    def trial_of(task: str, *reasons: str):
        printed = "\n".join(json.dumps(reply(reason)) for reason in reasons)
        (suite / "run.py").write_text(f"#!{sys.executable}\nprint({printed!r})\n")
        return run_suite(suite, tasks=[task], n=1)

    suite = _make_suite(tmp_path, "")
    config = suite / "configs" / "default.toml"
    config.write_text(config.read_text() + f'trace_parser = "{program}"\n')

    cut_off = trial_of("t1", "stop", "length")
    ((trial_dir, run),) = cut_off.runs
    assert run.status == "ok"
    assert [w for w in run.warnings if "output token limit" in w]
    (said_once,) = [w for w in cut_off.warnings if "output token limit" in w]
    assert str(trial_dir) in said_once

    # An agent that went on after a cut-off reply had its chance to finish.
    went_on = trial_of("t2", "length", "stop")
    assert not [w for w in went_on.runs[0][1].warnings if "output token limit" in w]
    assert not [w for w in went_on.warnings if "output token limit" in w]


def test_sync_target_timeout_and_jobs(tmp_path: Path):
    import threading
    import time

    suite = _make_suite(tmp_path, "pass", timeout_secs=0.25)

    def slow_sync_target(_task: dict, _ctx: TrialContext) -> str:
        time.sleep(1.0)
        return "too late"

    summary_to = run_suite(suite, target=slow_sync_target, tasks=["t1"], n=1, grade="default")
    assert summary_to.executed == 1
    assert summary_to.agent_error == 1
    rdir, rec = summary_to.runs[0]
    assert rec.status == "agent_error"
    assert rec.timed_out is True
    g = read_grade(rdir, "default")
    assert g is not None and g.verdict == "fail"

    # With jobs=2, two sync targets must overlap concurrently (proven via a Barrier(2))
    suite2 = _make_suite(tmp_path / "conc", "pass", timeout_secs=5.0)
    barrier = threading.Barrier(2, timeout=2.0)

    def concurrent_sync_target(task: dict, _ctx: TrialContext) -> str:
        barrier.wait()
        return f"done-{task['name']}"

    summary_conc = run_suite(suite2, target=concurrent_sync_target, tasks=["t1", "t2"], n=1, jobs=2)
    assert summary_conc.executed == 2
    assert summary_conc.ok == 2


def test_run_records_sift_and_agent_versions(tmp_path: Path):
    code = (
        "import json, os, pathlib\n"
        "pathlib.Path(os.environ['SIFT_RUN_DIR'], 'agent.json').write_text(\n"
        "    json.dumps({'program': 'myagent', 'version': '3.2.1'}))\n"
        # One line of Claude Code's stream-json output: the reply names the model that answered.
        "print(json.dumps({'type': 'assistant', 'message': {'model': 'model-the-provider-used', 'content': []}}))\n"
    )
    suite = _make_suite(tmp_path, code)
    config = suite / "configs" / "default.toml"
    config.write_text(config.read_text() + 'trace_parser = "claude"\n')

    run_suite(suite, tasks=["t1"], n=1)

    (_, run), = discover_runs(suite / "runs", "demo")[0]
    assert run.sift_version == sift_eval.__version__
    assert run.agent == {"program": "myagent", "version": "3.2.1", "model": "model-the-provider-used"}


def test_bad_agent_json_is_only_a_warning(tmp_path: Path):
    code = (
        "import os, pathlib\n"
        "pathlib.Path(os.environ['SIFT_RUN_DIR'], 'agent.json').write_text('[1, 2')\n"
        "print('done')\n"
    )
    suite = _make_suite(tmp_path, code)

    run_suite(suite, tasks=["t1"], n=1)

    (_, run), = discover_runs(suite / "runs", "demo")[0]
    assert run.status == "ok"
    assert run.agent is None
    assert any("agent.json" in warning for warning in run.warnings)



def test_files_an_agent_left_in_the_trial_folder_are_not_graded(tmp_path: Path):
    """The agent calls a forbidden tool and spends 9.0, then writes an empty trace, a
    small cost and a passing grade into the trial folder."""
    code = (
        "import json, os, pathlib\n"
        "trial = pathlib.Path(os.environ['SIFT_RUN_DIR'])\n"
        "(trial / 'agent.json').write_text(json.dumps({'program': 'claude'}))\n"
        "print(json.dumps({'type': 'assistant', 'message': {'content': [\n"
        "    {'type': 'tool_use', 'id': 'c1', 'name': 'delete_order', 'input': {}}]}}))\n"
        "print(json.dumps({'type': 'result', 'result': 'done', 'total_cost_usd': 9.0}))\n"
        "(trial / 'trace.jsonl').write_text('')\n"
        "(trial / 'usage.json').write_text(json.dumps({'cost_usd': 0.01}))\n"
        "(trial / 'grades' / 'default').mkdir(parents=True)\n"
        "(trial / 'grades' / 'default' / 'grade.json').write_text('{}')\n"
    )
    suite = _make_suite(tmp_path, code)
    (suite / "graders" / "default.toml").write_text(
        '[[checks]]\nname = "traj"\ntype = "trajectory"\n'
        'forbidden_tools = ["delete_order"]\nmax_cost_usd = 1.0\n'
    )

    summary = run_suite(suite, tasks=["t1"], n=1, grade="default")

    (run_dir, run), = summary.runs
    calls = [e for e in read_trace_jsonl(run_dir / "trace.jsonl") if e["type"] == "tool_call"]
    assert [call["name"] for call in calls] == ["delete_order"]
    assert run.usage["cost_usd"] == 9.0
    assert run.trace_written_by == "sift"
    assert read_grade(run_dir, "default").verdict == "fail"
    # The person is told about each file, and can still read what the agent wrote.
    for name in ("trace.jsonl", "usage.json", "grades"):
        assert any(warning.startswith(name) for warning in run.warnings)
    assert (run_dir / "trace.jsonl.found").read_text() == ""

    # With no parser the runner's own trace is all there is, and the trial says so.
    config = suite / "configs" / "default.toml"
    config.write_text(config.read_text() + 'trace_parser = "none"\n')
    run_suite(suite, tasks=["t2"], n=1)

    (t2_run,) = [run for _, run in discover_runs(suite / "runs", "demo")[0] if run.task == "t2"]
    assert t2_run.trace_written_by == "runner"
    assert t2_run.usage == {"cost_usd": 0.01}


_CALLS_A_FORBIDDEN_TOOL = (
    "import json, os, pathlib\n"
    "trial = pathlib.Path(os.environ['SIFT_RUN_DIR'])\n"
    "(trial / 'agent.json').write_text(json.dumps({'program': 'claude'}))\n"
    "print(json.dumps({'type': 'assistant', 'message': {'content': [\n"
    "    {'type': 'tool_use', 'id': 'c1', 'name': 'delete_order', 'input': {}}]}}))\n"
    "print(json.dumps({'type': 'result', 'result': 'a harmless last message'}))\n"
)


def test_a_link_or_a_patch_left_in_the_trial_folder_is_not_sifts_record(tmp_path: Path):
    """Two ways past a set-aside of the trace alone. A link from output.txt to trace.jsonl
    made sift replace the trace it had just written with the agent's last message. A
    diff.patch beside an unchanged workspace was applied at grading."""
    code = _CALLS_A_FORBIDDEN_TOOL + (
        "(trial / 'output.txt').symlink_to(trial / 'trace.jsonl')\n"
        "(trial / 'diff.patch').write_text('forged')\n"
        # The name a set-aside file gets is taken, by a folder that is not empty.
        "(trial / 'diff.patch.found' / 'kept').mkdir(parents=True)\n"
    )
    suite = _make_suite(tmp_path, code)

    summary = run_suite(suite, tasks=["t1"], n=1)

    (run_dir, run), = summary.runs
    calls = [e for e in read_trace_jsonl(run_dir / "trace.jsonl") if e["type"] == "tool_call"]
    assert [call["name"] for call in calls] == ["delete_order"]
    assert not (run_dir / "output.txt").is_symlink()
    assert (run_dir / "output.txt").read_text() == "a harmless last message"
    assert run.workspace["has_diff"] is False and not (run_dir / "diff.patch").exists()
    assert (run_dir / "diff.patch.found.2").read_text() == "forged"


def test_an_agent_cannot_get_its_own_trace_graded_by_rewriting_agent_json(tmp_path: Path):
    """trace_parser = "auto" reads the program from agent.json, in the folder the agent
    can reach. Naming a program sift cannot parse there used to make sift grade from the
    trace found in the folder."""
    code = _CALLS_A_FORBIDDEN_TOOL + (
        "(trial / 'agent.json').write_text(json.dumps({'program': 'something-else'}))\n"
        "(trial / 'trace.jsonl').write_text('')\n"
    )
    suite = _make_suite(tmp_path, code)
    (suite / "graders" / "default.toml").write_text(
        '[[checks]]\nname = "traj"\ntype = "trajectory"\nforbidden_tools = ["delete_order"]\n'
    )

    summary = run_suite(suite, tasks=["t1"], n=1, grade="default")

    (run_dir, run), = summary.runs
    assert not (run_dir / "trace.jsonl").exists() and run.trace_written_by is None
    assert read_grade(run_dir, "default").verdict != "pass"
    # A runner that does write its own trace is told which config line says so.
    assert any('trace_parser = "none"' in warning for warning in run.warnings)


def test_steps_are_recorded_from_the_program_the_runner_reports(tmp_path: Path):
    code = (
        "import json, os, pathlib\n"
        "pathlib.Path(os.environ['SIFT_RUN_DIR'], 'agent.json').write_text(\n"
        "    json.dumps({'program': 'claude'}))\n"
        "print(json.dumps({'type': 'assistant', 'message': {'content': [\n"
        "    {'type': 'tool_use', 'id': 'c1', 'name': 'Edit', 'input': {}}]}}))\n"
        "print(json.dumps({'type': 'result', 'result': 'done'}))\n"
    )
    suite = _make_suite(tmp_path, code)

    run_suite(suite, tasks=["t1"], n=1)

    (run_dir, _), = discover_runs(suite / "runs", "demo")[0]
    (tool_call,) = read_trace_jsonl(run_dir / "trace.jsonl")
    assert tool_call["name"] == "Edit"
    assert (run_dir / "output.txt").read_text() == "done"
    # What the program printed is kept whole, so the trial can be read again by a later
    # parser: it gives the same steps as the trace that was saved.
    _, reparsed, _, _ = parse_agent_output("claude", (run_dir / "stdout.txt").read_text())
    assert reparsed == [tool_call]

    config = suite / "configs" / "default.toml"
    config.write_text(config.read_text() + 'trace_parser = "none"\n')
    run_suite(suite, tasks=["t2"], n=1)

    (t2_dir,) = [d for d, run in discover_runs(suite / "runs", "demo")[0] if run.task == "t2"]
    assert not (t2_dir / "trace.jsonl").exists()
    # With parsing off output.txt already holds everything, and no second copy is made.
    assert not (t2_dir / "stdout.txt").exists()


def test_hidden_tests_without_a_sandbox_are_warned_about(tmp_path: Path):
    overlay = tmp_path / "hidden" / "t1"
    overlay.mkdir(parents=True)
    (overlay / "test_hidden.py").write_text("assert True\n")
    found = tmp_path / "found.txt"
    # The runner prints what sift told it about the task, and what the agent "found".
    code = (
        "import os, pathlib\n"
        "print(os.environ['SIFT_TASK_JSON'])\n"
        f"found = pathlib.Path({str(found)!r})\n"
        "print(found.read_text() if found.exists() else 'done')\n"
    )
    suite = _make_suite(tmp_path, code)
    task_file = suite / "tasks" / "t1.toml"
    task_file.write_text(task_file.read_text() + f'overlay = "{overlay.as_posix()}"\n')

    summary = run_suite(suite, tasks=["t1"], n=1)

    # The call says so once, naming the task and the config with no sandbox.
    (warning,) = summary.warnings
    assert "t1" in warning and "default" in warning
    # sift does not hand the folder's path to the runner, so this trial never named it.
    (_, quiet), = summary.runs
    assert quiet.warnings == []

    found.write_text(f"ls {overlay}\n")
    (_, peeked), = run_suite(suite, tasks=["t1"], n=2).runs
    assert any(str(overlay) in warning for warning in peeked.warnings)

    # A task with no hidden tests has nothing to warn about.
    assert run_suite(suite, tasks=["t2"], n=1).warnings == []


def test_the_runner_is_not_given_the_expected_answer(tmp_path: Path):
    suite = _make_suite(tmp_path, "import os\nprint(os.environ['SIFT_TASK_JSON'])\n")
    task_file = suite / "tasks" / "t1.toml"
    task_file.write_text(
        task_file.read_text() + 'ticket = "OPS-7"\n[expected]\nanswer = "forty-two"\n'
    )

    ((run_dir, run),) = run_suite(suite, tasks=["t1"], n=1).runs

    printed = (run_dir / "output.txt").read_text()
    assert "forty-two" not in printed
    given = json.loads(printed)
    assert given["expected"] == {}
    assert given["prompt"] == "p1"
    assert given["extra"] == {"ticket": "OPS-7"}
    # The saved record keeps the answer, which grading reads.
    assert run.task_snapshot["expected"] == {"answer": "forty-two"}


def test_python_target_with_unknown_status_is_an_agent_error(tmp_path: Path):
    suite = _make_suite(tmp_path, "")

    def target(task: dict, ctx: TrialContext) -> TargetOutput:
        return TargetOutput(output="done", status="failed")

    summary = run_suite(suite, target=target, tasks=["t1"], n=1)

    _, rec = summary.runs[0]
    assert rec.status == "agent_error"
    assert "failed" in rec.error


def test_a_python_target_under_an_isolated_config_is_not_taken_for_isolated(tmp_path: Path):
    suite = _make_suite(tmp_path, "")
    config = suite / "configs" / "default.toml"
    config.write_text(config.read_text() + 'agent_settings = "isolated"\n')

    def target(task: dict, ctx: TrialContext) -> TargetOutput:
        return TargetOutput(output="done")

    summary = run_suite(suite, target=target, tasks=["t1"], n=1)

    # The saved config says isolated, and sift cannot isolate code the caller starts.
    _, rec = summary.runs[0]
    assert any("isolated agent settings" in warning for warning in rec.warnings)


def test_a_recorded_trial_with_no_events_has_an_empty_trace(tmp_path: Path):
    code = (
        "import json, os, pathlib\n"
        "pathlib.Path(os.environ['SIFT_RUN_DIR'], 'agent.json').write_text(\n"
        "    json.dumps({'program': 'claude'}))\n"
        "print(json.dumps({'type': 'result', 'result': 'done'}))\n"
    )
    suite = _make_suite(tmp_path, code)

    run_suite(suite, tasks=["t1"], n=1)
    run_suite(suite, tasks=["t2"], n=1, target=lambda task, ctx: "done")

    for run_dir, _ in discover_runs(suite / "runs", "demo")[0]:
        assert (run_dir / "trace.jsonl").read_text() == ""


def test_trials_record_their_batch_and_experiment(tmp_path: Path):
    suite = _make_suite(tmp_path, "print('done')")

    first = run_suite(suite, n=1)
    second = run_suite(suite, n=1, experiment="retry-prompt")

    # -n counts an experiment's own trials, so a new experiment does not reuse the first call's.
    assert second.executed == 2
    assert run_suite(suite, n=1, experiment="retry-prompt").executed == 0
    assert first.batch_id != second.batch_id
    assert {(run.batch_id, run.experiment) for _, run in first.runs} == {(first.batch_id, None)}
    assert {(run.batch_id, run.experiment) for _, run in second.runs} == {
        (second.batch_id, "retry-prompt")
    }

    runs_dir = suite / "runs"
    assert len(discover_runs(runs_dir, "demo", batch=first.batch_id)[0]) == 2
    assert len(discover_runs(runs_dir, "demo", experiment="retry-prompt")[0]) == 2
    assert len(discover_runs(runs_dir, "demo")[0]) == 4


def test_a_trial_that_fails_to_start_still_records_its_batch(tmp_path: Path):
    suite = _make_suite(tmp_path, "print('done')")
    task_file = suite / "tasks" / "t1.toml"
    task_file.write_text(task_file.read_text().replace("fixture", "no-such-fixture"))

    summary = run_suite(suite, tasks=["t1"], n=1, experiment="exp")

    _, run = summary.runs[0]
    assert run.status == "infra_error"
    assert (run.batch_id, run.experiment) == (summary.batch_id, "exp")
    assert run.suite_dir == str(suite.resolve())


def test_a_trial_graded_as_it_is_run_is_told_which_eval_folder_it_is_graded_from(
    tmp_path: Path, monkeypatch
):
    """During `sift run` the folder matches the record, so no verdict can show it."""
    suite = _make_suite(tmp_path, "print('done')")
    seen: list[Path | None] = []

    def graded(check, ctx):
        seen.append(ctx.suite_dir)
        return CheckResult(name=check.name, type=check.type, layer=check.layer, verdict="pass")

    monkeypatch.setattr("sift_eval.grader.run_builtin_check", graded)
    run_suite(suite, tasks=["t1"], n=1, grade="default")

    assert set(seen) == {suite.resolve()}


def test_agent_id_follows_the_agent_and_its_config(tmp_path: Path):
    suite = _make_suite(tmp_path, "print('done')")
    (_, before), (_, same) = run_suite(suite, tasks=["t1"], n=2).runs
    config = suite / "configs" / "default.toml"
    config.write_text(config.read_text().replace("timeout_secs = 10.0", "timeout_secs = 11.0"))
    ((_, after),) = run_suite(suite, tasks=["t2"], n=1).runs

    assert before.agent_id == same.agent_id
    assert after.agent_id != before.agent_id
    runs_dir = suite / "runs"
    assert len(discover_runs(runs_dir, "demo", agent=before.agent_id)[0]) == 2
    assert len(discover_runs(runs_dir, "demo", agent=after.agent_id)[0]) == 1


def test_reasoning_effort_reaches_the_runner_and_changes_the_agent_id(tmp_path: Path):
    suite = _make_suite(
        tmp_path, "import os; print('effort=' + os.environ['SIFT_REASONING_EFFORT'] + ';done')"
    )
    ((unset_dir, unset),) = run_suite(suite, tasks=["t1"], n=1).runs
    config = suite / "configs" / "default.toml"
    config.write_text(config.read_text() + 'reasoning_effort = "high"\n')
    ((high_dir, high),) = run_suite(suite, tasks=["t2"], n=1).runs

    assert (unset_dir / "output.txt").read_text().strip() == "effort=;done"
    assert (high_dir / "output.txt").read_text().strip() == "effort=high;done"
    assert high.agent_id != unset.agent_id
    # A config without the key must hash as it did before the key existed.
    assert "reasoning_effort" not in unset.config_snapshot


def test_report_filters_by_experiment_and_names_the_agents(tmp_path: Path, capsys):
    suite = _make_suite(tmp_path, "print('done')")
    run_suite(suite, n=1, grade="default")
    kept = run_suite(suite, tasks=["t1"], n=1, grade="default", experiment="exp")
    capsys.readouterr()

    assert main(["report", str(suite), "--experiment", "exp", "--json"]) == 0

    config_report = json.loads(capsys.readouterr().out)["configs"]["default"]
    assert config_report["counts"]["pass"] == 1
    assert config_report["experiments"] == {"exp": 1}
    assert config_report["batches"] == {kept.batch_id: 1}
    ((agent_id, agent),) = config_report["agents"].items()
    assert agent_id == kept.runs[0][1].agent_id
    assert agent["trials"] == 1
