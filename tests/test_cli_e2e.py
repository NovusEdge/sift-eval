import base64
import json
import os
import signal
import stat
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from sift_eval.cli import main
from sift_eval.store import load_suite

REPO_ROOT = Path(__file__).resolve().parent.parent
# With forward slashes: a backslash in a TOML string starts an escape.
PYTHON = Path(sys.executable).as_posix()


def test_cli_full_lifecycle(tmp_path: Path, capsys):
    suite_dir = tmp_path / "evals"
    assert main(["init", str(suite_dir), "--template", "coding-agent"]) == 0
    assert (suite_dir / "eval.toml").is_file()

    # Create a real fixture repo and a deterministic mock runner + mock sandbox wrapper
    fx = tmp_path / "fixture"
    fx.mkdir()
    (fx / "calc.py").write_text("def add(a, b):\n    return a - b\n")
    (fx / "test_calc.py").write_text("from calc import add\ndef test_add():\n    assert add(2, 3) == 5\n")

    runner = suite_dir / "mock_agent.py"
    runner.write_text(
        f"#!{sys.executable}\n"
        "import pathlib\n"
        "pathlib.Path('calc.py').write_text('def add(a, b):\\n    return a + b\\n')\n"
        "print('fixed')\n"
    )
    runner.chmod(runner.stat().st_mode | stat.S_IEXEC)

    sandbox_log = tmp_path / "sandbox_modes.log"
    sandbox = suite_dir / "mock_sandbox.py"
    sandbox.write_text(
        f"#!{sys.executable}\n"
        "import subprocess, sys, pathlib\n"
        "args = sys.argv[1:]\n"
        "mode = args[args.index('--mode') + 1]\n"
        f"with open({str(sandbox_log)!r}, 'a') as f: f.write(mode + '\\n')\n"
        "cmd = args[args.index('--') + 1:]\n"
        # Windows starts no .py file by itself.
        "sys.exit(subprocess.call([sys.executable, *cmd] if cmd[0].endswith('.py') else cmd))\n"
    )
    sandbox.chmod(sandbox.stat().st_mode | stat.S_IEXEC)

    (suite_dir / "tasks" / "example.toml").write_text(
        f'name = "fix-add"\nprompt = "Fix add"\nworkspace = "{fx.as_posix()}"\nimmutable_paths = ["test_calc.py"]\n'
    )
    (suite_dir / "configs" / "default.toml").write_text(
        'name = "default"\nrunner = "../mock_agent.py"\nsandbox = "../mock_sandbox.py"\n'
    )
    (suite_dir / "graders" / "default.toml").write_text(
        'name = "default"\n\n'
        '[[checks]]\nname = "dg"\ntype = "diff_guard"\nanti_cheat = true\nrequired = true\n\n'
        '[[checks]]\nname = "ut"\ntype = "test_truth"\nframework = "pytest"\n'
        f'cmd = "{PYTHON} -m pytest -q"\nneeds_workspace = true\nrequired = true\n'
    )

    assert main(["run", str(suite_dir), "-n", "3", "-g"]) == 0
    modes = sandbox_log.read_text().splitlines()
    assert "runner" in modes and "checker" in modes

    assert main(["grade", str(suite_dir), "--regrade"]) == 0

    capsys.readouterr()
    assert main(["report", str(suite_dir), "--k", "3", "--json"]) == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["configs"]["default"]["pass^3"] == 1.0

    assert main(["gate", str(suite_dir), "--k", "3", "--min-trials", "3", "--min-pass-all-k", "1.0"]) == 0

    trial_dirs = list((suite_dir / "runs" / rep["suite"] / "fix-add" / "default").iterdir())
    assert len(trial_dirs) == 3
    assert main(["inspect", str(trial_dirs[0])]) == 0


def test_inspect_prints_a_check_note_that_stdout_cannot_encode(tmp_path: Path, capsys):
    suite_dir = tmp_path / "evals"
    for folder in ("tasks", "configs", "graders", "overlays/t"):
        (suite_dir / folder).mkdir(parents=True)
    # The agent names a file in the overlay with a lone surrogate, which the fail note repeats.
    path = f"{suite_dir / 'overlays' / 't'}/a\ud800"
    call = {"type": "tool_call", "name": "read", "args": {"filePath": path}, "turn": 1}
    runner = suite_dir / "run.py"
    runner.write_text(
        f"#!{sys.executable}\nimport os, pathlib\n"
        "trace = pathlib.Path(os.environ['SIFT_RUN_DIR']) / 'trace.jsonl'\n"
        f"trace.write_text({json.dumps(call)!r})\n"
    )
    runner.chmod(runner.stat().st_mode | stat.S_IEXEC)
    (suite_dir / "eval.toml").write_text(
        'name = "demo"\ndefault_config = "default"\ndefault_grader = "default"\n'
    )
    (suite_dir / "tasks" / "t.toml").write_text('name = "t"\nprompt = "p"\noverlay = "../overlays/t"\n')
    (suite_dir / "configs" / "default.toml").write_text(
        'name = "default"\nrunner = "../run.py"\ntrace_parser = "none"\n'
    )
    (suite_dir / "graders" / "default.toml").write_text(
        'name = "default"\n[[checks]]\nname = "hidden"\ntype = "overlay_guard"\n'
    )
    assert main(["run", str(suite_dir), "-g"]) == 0
    (trial_dir,) = (suite_dir / "runs" / "demo" / "t" / "default").iterdir()
    capsys.readouterr()

    assert main(["inspect", str(trial_dir)]) == 0
    assert "[fail] hidden" in capsys.readouterr().out


def test_grade_fails_a_trial_that_read_the_eval_folder_also_after_the_eval_moved(
    tmp_path: Path, capsys
):
    suite_dir = tmp_path / "evals"
    for folder in ("tasks", "configs", "graders"):
        (suite_dir / folder).mkdir(parents=True)
    grader = suite_dir / "graders" / "default.toml"
    runner = suite_dir / "run.py"
    # Both trials name a file of their own by its full path; one also reads the grader.
    runner.write_text(
        f"#!{sys.executable}\nimport json, os, pathlib\n"
        "run_dir = pathlib.Path(os.environ['SIFT_RUN_DIR'])\n"
        "paths = [str(run_dir / 'output.txt')]\n"
        "if os.environ['SIFT_PROMPT'] == 'peek':\n"
        f"    paths.append({str(grader)!r})\n"
        "(run_dir / 'trace.jsonl').write_text(''.join(\n"
        "    json.dumps({'type': 'tool_call', 'name': 'read', 'args': {'filePath': p}, 'turn': 1})\n"
        "    + '\\n' for p in paths))\n"
    )
    runner.chmod(runner.stat().st_mode | stat.S_IEXEC)
    (suite_dir / "eval.toml").write_text(
        'name = "demo"\ndefault_config = "default"\ndefault_grader = "default"\n'
    )
    for task in ("peek", "stay"):
        (suite_dir / "tasks" / f"{task}.toml").write_text(f'name = "{task}"\nprompt = "{task}"\n')
    (suite_dir / "configs" / "default.toml").write_text(
        'name = "default"\nrunner = "../run.py"\ntrace_parser = "none"\n'
    )
    grader.write_text('name = "default"\n[[checks]]\nname = "stayed-out"\ntype = "eval_guard"\n')
    assert main(["run", str(suite_dir)]) == 0

    def verdicts(eval_dir: Path) -> dict[str, str]:
        found = {}
        for task in ("peek", "stay"):
            (trial_dir,) = (eval_dir / "runs" / "demo" / task / "default").iterdir()
            capsys.readouterr()
            assert main(["inspect", str(trial_dir)]) == 0
            found[task] = "fail" if "[fail] stayed-out" in capsys.readouterr().out else "pass"
        return found

    assert main(["grade", str(suite_dir)]) == 0
    assert verdicts(suite_dir) == {"peek": "fail", "stay": "pass"}

    moved = suite_dir.rename(tmp_path / "moved")
    assert main(["grade", str(moved), "--regrade"]) == 0
    assert verdicts(moved) == {"peek": "fail", "stay": "pass"}


def test_snippet_scripts_are_executable():
    # A suite names these files as its runner or sandbox and sift executes the path directly.
    scripts = sorted((REPO_ROOT / "snippets").glob("*/*.py"))
    assert scripts
    assert [str(s) for s in scripts if not os.access(s, os.X_OK)] == []


def test_bundled_runners_write_agent_json(tmp_path: Path):
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    for name in ("claude", "codex", "pi", "opencode"):
        script = fake_bin / name
        script.write_text(
            "#!/usr/bin/env bash\n"
            f'if [[ "$1" == "--version" ]]; then echo "{name} 9.9.9"; echo "second line"; exit 0; fi\n'
            "cat > /dev/null\n"
        )
        script.chmod(0o755)
    env = dict(os.environ, PATH=f"{fake_bin}:{os.environ.get('PATH', '')}", SIFT_PROMPT="hi")
    env.update(ANTHROPIC_API_KEY="dummy", OPENAI_API_KEY="dummy")

    for name in ("claude", "codex", "pi", "opencode"):
        run_dir = tmp_path / f"run-{name}"
        run_dir.mkdir()
        runner = REPO_ROOT / "snippets" / "runners" / f"run-{name}.py"
        res = subprocess.run(
            [sys.executable, str(runner)], env=dict(env, SIFT_RUN_DIR=str(run_dir)), capture_output=True, text=True
        )
        assert res.returncode == 0, res.stderr
        assert json.loads((run_dir / "agent.json").read_text()) == {
            "program": name,
            "version": f"{name} 9.9.9",
            "settings": "user",
        }


def _fake_agent_program(fake_bin: Path, name: str, body: str) -> None:
    """A stand-in for an agent CLI on PATH: it answers --version, then runs `body`."""
    fake_bin.mkdir(exist_ok=True)
    script = fake_bin / name
    script.write_text(
        "#!/usr/bin/env bash\n"
        f'if [[ "$1" == "--version" ]]; then echo "{name} 9.9.9"; exit 0; fi\n'
        f"cat > /dev/null\n{body}\n"
    )
    script.chmod(0o755)


# What `opencode debug paths` prints, for a stand-in opencode on PATH.
FAKE_OPENCODE_PATHS = (
    'if [[ "$1 $2" == "debug paths" ]]; then\n'
    '  echo "home       ${OPENCODE_TEST_HOME:-$HOME}"\n'
    '  echo "data       $XDG_DATA_HOME/opencode"\n'
    '  echo "config     $XDG_CONFIG_HOME/opencode"\n'
    '  echo "state      $XDG_STATE_HOME/opencode"\n'
    "  exit 0\n"
    "fi"
)


@pytest.mark.skipif(os.name != "posix", reason="stops a process group")
def test_a_runner_passes_on_what_the_agent_prints_while_it_still_runs(tmp_path: Path):
    """sift stops a runner at the time limit, and what the agent printed until then is the
    trial's trace. A real opencode trial whose model call stalled once kept none of it."""
    fake_bin = tmp_path / "bin"
    still_working = 'echo \'{"type":"first step"}\'; echo "a note" >&2; sleep 30'
    env = dict(
        os.environ,
        PATH=f"{fake_bin}:{os.environ.get('PATH', '')}",
        ANTHROPIC_API_KEY="dummy",
        OPENAI_API_KEY="dummy",
        SIFT_PROMPT="fix it",
        SIFT_RUN_DIR=str(tmp_path),
    )
    for name in ("claude", "codex", "pi", "opencode"):
        _fake_agent_program(fake_bin, name, still_working)
        runner = subprocess.Popen(
            [sys.executable, str(REPO_ROOT / "snippets" / "runners" / f"run-{name}.py")],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
        )
        try:
            assert runner.stdout.readline() == '{"type":"first step"}\n', name
            assert runner.stderr.readline() == "a note\n", name
            assert runner.poll() is None, f"{name}: the output came only after the agent ended"
        finally:
            os.killpg(runner.pid, signal.SIGKILL)
            runner.wait()


@pytest.mark.parametrize(
    ("name", "settings"),
    [
        ("claude", "user"),
        ("claude", "isolated"),
        ("codex", "user"),
        ("codex", "isolated"),
        ("pi", "user"),
        ("opencode", "user"),
        ("opencode", "isolated"),
    ],
)
def test_a_runner_starts_the_agent_program_without_sift_variables(
    tmp_path: Path, name: str, settings: str
):
    """They hold the task file, the config and where the trial's record is kept."""
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    seen = tmp_path / "seen.txt"
    program = fake_bin / name
    # Every start is recorded, the one for --version included.
    program.write_text(
        "#!/usr/bin/env bash\n"
        f"env >> {str(seen)!r}\n"
        f'if [[ "$1" == "--version" ]]; then echo "{name} 9.9.9"; exit 0; fi\n'
        f"{FAKE_OPENCODE_PATHS}\n"
        "cat > /dev/null\necho ran\n"
    )
    program.chmod(0o755)
    trial_dir = tmp_path / "trial"
    trial_dir.mkdir()
    env = dict(
        os.environ,
        PATH=f"{fake_bin}:{os.environ.get('PATH', '')}",
        ANTHROPIC_API_KEY="dummy",
        OPENAI_API_KEY="dummy",
        # With a key Codex's isolated start copies no login.
        CODEX_API_KEY="dummy",
        # Where an isolated start makes the agent's config folder.
        TMPDIR=str(tmp_path),
        XDG_CACHE_HOME=str(tmp_path / "cache"),
        SIFT_AGENT_SETTINGS=settings,
        KEEP_ME="yes",
        SIFT_PROMPT="fix it",
        SIFT_RUN_DIR=str(trial_dir),
        SIFT_TASK_JSON="{}",
        SIFT_CONFIG_JSON="{}",
        # Windows does not tell names apart by case.
        sift_lower_case="x",
    )

    runner = subprocess.run(
        [sys.executable, str(REPO_ROOT / "snippets" / "runners" / f"run-{name}.py")],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert runner.stdout == "ran\n", runner.stderr
    given = seen.read_text().splitlines()
    assert given.count("KEEP_ME=yes") >= 2
    assert [line for line in given if line.upper().startswith("SIFT_")] == []
    # The runner itself still knows the folder: it reports the agent program there.
    reported = json.loads((trial_dir / "agent.json").read_text())
    assert (reported["program"], reported["settings"]) == (name, settings)


def test_isolated_agent_settings_reach_claude_code_and_the_record(tmp_path: Path, monkeypatch, capsys):
    home = tmp_path / "home"
    (home / ".claude").mkdir(parents=True)
    login_file = home / ".claude" / ".credentials.json"

    def save_login(valid_for_secs: float) -> None:
        expires_at = (time.time() + valid_for_secs) * 1000
        login = {"accessToken": "saved-token", "refreshToken": "r", "expiresAt": expires_at}
        login_file.write_text(json.dumps({"claudeAiOauth": login}))

    seen = tmp_path / "seen.txt"
    init_event = {
        "type": "system",
        "subtype": "init",
        "plugins": [{"name": "docket", "path": "/p"}],
        "skills": ["mermaid", "project-skill"],
        "mcp_servers": [{"name": "linear", "status": "connected"}],
    }
    _fake_agent_program(
        tmp_path / "bin",
        "claude",
        f"echo \"$CLAUDE_CONFIG_DIR|$CLAUDE_CODE_OAUTH_TOKEN\" >> {str(seen)!r}\n"
        f"echo {json.dumps(json.dumps({'type': 'system', 'subtype': 'hook_started'}))}\n"
        f"echo {json.dumps(json.dumps(init_event))}",
    )
    monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("HOME", str(home))
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CONFIG_DIR"):
        monkeypatch.delenv(name, raising=False)

    suite_dir = tmp_path / "evals"
    assert main(["init", str(suite_dir), "--template", "coding-agent"]) == 0
    runner = f"{PYTHON} {(REPO_ROOT / 'snippets' / 'runners' / 'run-claude.py').as_posix()}"
    for name, extra in (("mine", ""), ("isolated", 'agent_settings = "isolated"\n')):
        (suite_dir / "configs" / f"{name}.toml").write_text(
            f'name = "{name}"\nrunner = "{runner}"\ntimeout_secs = 60\n{extra}'
        )

    def run(config: str, *, exit_code: int = 0) -> dict:
        saved_before = set((suite_dir / "runs").rglob("run.json"))
        assert main(["run", str(suite_dir), "-c", config]) == exit_code
        capsys.readouterr()
        (new_trial,) = set((suite_dir / "runs").rglob("run.json")) - saved_before
        return json.loads(new_trial.read_text())

    save_login(valid_for_secs=3600)
    mine = run("mine")
    assert mine["agent"]["settings"] == "user"
    # With the person's own settings the runner leaves the environment as it found it.
    assert seen.read_text().splitlines() == ["|"]
    # The default is not saved, so every config written before the key keeps its agent id.
    assert "agent_settings" not in mine["config_snapshot"]

    isolated = run("isolated")
    assert isolated["config_snapshot"]["agent_settings"] == "isolated"
    assert isolated["agent"]["settings"] == "isolated"
    assert isolated["agent"]["loaded"] == {
        "plugins": ["docket"],
        "skills": ["mermaid", "project-skill"],
        "mcp_servers": ["linear"],
        "hooks_run": 1,
    }
    assert not any("isolated agent settings" in warning for warning in isolated["warnings"])
    config_dir, token = seen.read_text().splitlines()[-1].split("|")
    # A directory of its own, gone after the trial, and the saved login without its file.
    assert config_dir and Path(config_dir) != home / ".claude"
    assert not Path(config_dir).exists()
    assert token == "saved-token"

    assert main(["report", str(suite_dir), "--json"]) == 0
    configs = json.loads(capsys.readouterr().out)["configs"]
    assert configs["mine"]["agent_settings"] == {"user": 1}
    assert configs["isolated"]["agent_settings"] == {"isolated": 1}

    # A login that runs out before the trial's time limit is not handed over: the trial is
    # sift's failure to start the agent, and the agent never runs.
    save_login(valid_for_secs=30)
    starts_before = len(seen.read_text().splitlines())
    assert run("isolated", exit_code=1)["status"] == "infra_error"
    assert len(seen.read_text().splitlines()) == starts_before

    # A runner that does not know the setting runs the agent as before; the record says so.
    (suite_dir / "configs" / "unaware.toml").write_text(
        'name = "unaware"\nrunner = "echo"\nagent_settings = "isolated"\n'
    )
    unaware = run("unaware")
    assert (unaware["agent"] or {}).get("settings") is None
    assert any("isolated agent settings" in warning for warning in unaware["warnings"])

    # agent.json is in reach of any runner, and of the agent through SIFT_RUN_DIR. What it
    # says about settings must not stop a report or an inspect of the eval.
    odd_runner = tmp_path / "odd_runner.py"
    odd_runner.write_text(
        "import json, os, pathlib\n"
        "pathlib.Path(os.environ['SIFT_RUN_DIR'], 'agent.json').write_text(json.dumps(\n"
        "    {'program': 'x', 'settings': ['isolated'], 'loaded': 'yes',\n"
        "     'env_kept_out': {'CLAUDE_X': 1}}))\n"
    )
    (suite_dir / "configs" / "odd.toml").write_text(
        f'name = "odd"\nrunner = "{PYTHON} {odd_runner.as_posix()}"\n'
    )
    odd = run("odd")
    assert odd["agent"] == {"program": "x"}
    assert "CLAUDE_X" not in odd["env_kept_out"]
    assert main(["report", str(suite_dir), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["configs"]["odd"]["agent_settings"] == {"untracked": 1}
    (odd_dir,) = (suite_dir / "runs").rglob(odd["trial_id"])
    assert main(["inspect", str(odd_dir)]) == 0

    (suite_dir / "configs" / "typo.toml").write_text('name = "typo"\nagent_settings = "isolate"\n')
    with pytest.raises(ValueError, match="agent_settings"):
        load_suite(suite_dir)


def test_an_isolated_claude_trial_starts_without_the_callers_claude_settings(
    tmp_path: Path, monkeypatch, capsys
):
    """A session's settings file can set variables for its commands. In the shell that
    starts `sift run` they look like the person's own, and they change how the agent
    of a trial behaves."""
    seen = tmp_path / "seen.txt"
    _fake_agent_program(
        tmp_path / "bin",
        "claude",
        f"env | cut -d= -f1 | grep '^CLAUDE' | sort | tr '\\n' ' ' >> {str(seen)!r}\n"
        f"echo >> {str(seen)!r}",
    )
    monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}")
    # The runner looks for a saved login in the home folder before it starts the agent.
    (tmp_path / "home" / ".claude").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    agent_program_prefixes = ("CLAUDE", "ANTHROPIC_", "CODEX_", "OPENAI_")
    for name in [name for name in os.environ if name.startswith(agent_program_prefixes)]:
        monkeypatch.delenv(name)
    monkeypatch.setenv("CLAUDE_CODE_ENABLE_TODO_TOOLS", "1")
    monkeypatch.setenv("CLAUDE_AUTOCOMPACT_PCT_OVERRIDE", "50")
    # Chooses the provider, so the agent could not reach its model without it.
    monkeypatch.setenv("CLAUDE_CODE_USE_BEDROCK", "1")

    suite_dir = tmp_path / "evals"
    assert main(["init", str(suite_dir), "--template", "coding-agent"]) == 0
    runner = f"{PYTHON} {(REPO_ROOT / 'snippets' / 'runners' / 'run-claude.py').as_posix()}"
    for name, extra in (("mine", ""), ("isolated", 'agent_settings = "isolated"\n')):
        (suite_dir / "configs" / f"{name}.toml").write_text(
            f'name = "{name}"\nrunner = "{runner}"\ntimeout_secs = 60\n{extra}'
            # What the config asks for itself is the eval's setting, not the caller's.
            'passthrough_env = ["CLAUDE_AUTOCOMPACT_PCT_OVERRIDE"]\n'
        )

    def run(config: str) -> dict:
        saved_before = set((suite_dir / "runs").rglob("run.json"))
        assert main(["run", str(suite_dir), "-c", config]) == 0
        capsys.readouterr()
        (new_trial,) = set((suite_dir / "runs").rglob("run.json")) - saved_before
        return json.loads(new_trial.read_text())

    from_the_caller = [
        "CLAUDE_AUTOCOMPACT_PCT_OVERRIDE",
        "CLAUDE_CODE_ENABLE_TODO_TOOLS",
        "CLAUDE_CODE_USE_BEDROCK",
    ]
    mine = run("mine")
    assert seen.read_text().split() == from_the_caller
    assert mine["agent_env"] == from_the_caller

    isolated = run("isolated")
    assert seen.read_text().splitlines()[-1].split() == [
        "CLAUDE_AUTOCOMPACT_PCT_OVERRIDE",
        "CLAUDE_CODE_USE_BEDROCK",
        "CLAUDE_CONFIG_DIR",
    ]
    assert isolated["env_kept_out"] == ["CLAUDE_CODE_ENABLE_TODO_TOOLS"]
    assert isolated["agent_env"] == ["CLAUDE_AUTOCOMPACT_PCT_OVERRIDE", "CLAUDE_CODE_USE_BEDROCK"]

    # The report says that the trials did not all run with the same variables.
    assert main(["report", str(suite_dir), "--json"]) == 0
    configs = json.loads(capsys.readouterr().out)["configs"]
    assert configs["mine"]["agent_env"] == [{"names": from_the_caller, "trials": 1}]
    assert main(["report", str(suite_dir)]) == 0
    assert "2 different sets of agent-program variables" in capsys.readouterr().out
    assert main(["inspect", str(next((suite_dir / "runs").rglob("run.json")).parent)]) == 0
    assert "CLAUDE_CODE_USE_BEDROCK" in capsys.readouterr().out


def test_isolated_codex_runs_on_a_copy_of_the_login_and_keeps_a_renewal(tmp_path: Path):
    home = tmp_path / "home"
    (home / ".codex").mkdir(parents=True)
    saved_login = home / ".codex" / "auth.json"
    (home / ".codex" / "config.toml").write_text("[mcp_servers.linear]\n")
    seen = tmp_path / "seen.txt"
    # The stand-in writes down its CODEX_HOME and what is in it. Told to, it renews the
    # login there the way Codex does, by a rename, or writes one to the person's own file.
    _fake_agent_program(
        tmp_path / "bin",
        "codex",
        f'{{ echo "$CODEX_HOME"; ls "$CODEX_HOME" | tr "\\n" " "; echo; '
        f'cat "$CODEX_HOME/auth.json" 2>/dev/null; }} > {str(seen)!r}\n'
        'if [[ -n "${FAKE_RENEWED:-}" ]]; then\n'
        '  printf "%s" "$FAKE_RENEWED" > "$CODEX_HOME/auth.json.new"\n'
        '  mv "$CODEX_HOME/auth.json.new" "$CODEX_HOME/auth.json"\n'
        "fi\n"
        f'if [[ -n "${{FAKE_OWN_RENEWAL:-}}" ]]; then printf "%s" "$FAKE_OWN_RENEWAL" > {str(saved_login)!r}; fi\n'
        'if [[ -n "${FAKE_HANGS:-}" ]]; then sleep 30; fi',
    )
    env = {
        key: value
        for key, value in os.environ.items()
        if key not in ("CODEX_HOME", "CODEX_API_KEY", "OPENAI_API_KEY", "XDG_CACHE_HOME")
    }
    env.update(
        PATH=f"{tmp_path / 'bin'}{os.pathsep}{env['PATH']}",
        HOME=str(home),
        SIFT_PROMPT="hi",
        SIFT_AGENT_SETTINGS="isolated",
    )

    runner = str(REPO_ROOT / "snippets" / "runners" / "run-codex.py")
    now = datetime.now(timezone.utc)

    def login(*, token_ends_in: timedelta | None, renewed_ago: timedelta, refresh: str = "r1") -> str:
        """An auth.json as Codex writes it: the access token's end date is a claim in it."""
        tokens = {"refresh_token": refresh, "account_id": "acct-1"}
        if token_ends_in is not None:
            claims = json.dumps({"exp": (now + token_ends_in).timestamp()}).encode()
            tokens["access_token"] = f"h.{base64.urlsafe_b64encode(claims).decode().rstrip('=')}.s"
        return json.dumps({"tokens": tokens, "last_refresh": (now - renewed_ago).isoformat()})

    fresh = login(token_ends_in=timedelta(days=2), renewed_ago=timedelta(days=1))
    renewed = login(token_ends_in=timedelta(days=10), renewed_ago=timedelta(0), refresh="r2")

    def run_codex(saved: str = fresh, **extra: str) -> subprocess.CompletedProcess[str]:
        saved_login.write_text(saved)
        seen.unlink(missing_ok=True)
        return subprocess.run(
            [sys.executable, runner], env=dict(env, **extra), capture_output=True, text=True
        )

    def refresh_token_saved() -> str:
        return json.loads(saved_login.read_text())["tokens"]["refresh_token"]

    assert run_codex().returncode == 0
    codex_home, held, login_seen = seen.read_text().splitlines()
    assert Path(codex_home) != home / ".codex" and not Path(codex_home).exists()
    assert held.split() == ["auth.json"]
    assert login_seen == fresh

    # With a key in the environment the login is not copied at all.
    assert run_codex(CODEX_API_KEY="k").returncode == 0
    assert seen.read_text().splitlines()[1].split() == []

    # Codex replaces the refresh token when it renews a login, so the new one must reach
    # the person's own file or their next start is logged out.
    assert run_codex(FAKE_RENEWED=renewed).returncode == 0
    assert refresh_token_saved() == "r2"

    # Anything else left in the copy is not a renewal and must not replace a login that works.
    for not_a_renewal in ("{}", '{"tokens": {"refresh_token": "", "account_id": "acct-1"}}'):
        assert run_codex(FAKE_RENEWED=not_a_renewal).returncode == 0
        assert refresh_token_saved() == "r1"

    # Nor is a login for another account: it is not a renewal of the one that was copied.
    other_account = json.loads(renewed)
    other_account["tokens"]["account_id"] = "acct-2"
    assert run_codex(FAKE_RENEWED=json.dumps(other_account)).returncode == 0
    assert refresh_token_saved() == "r1"

    # The person's own Codex renewed during the trial: theirs is the newer login.
    own = login(token_ends_in=timedelta(days=10), renewed_ago=timedelta(0), refresh="r3")
    assert run_codex(FAKE_RENEWED=renewed, FAKE_OWN_RENEWAL=own).returncode == 0
    assert refresh_token_saved() == "r3"

    # When the renewed login cannot be saved, the only copy of it is kept and named.
    if os.geteuid() != 0:
        (home / ".codex").chmod(0o500)
        try:
            unsaved = run_codex(FAKE_RENEWED=renewed)
        finally:
            (home / ".codex").chmod(0o700)
        kept = Path(seen.read_text().splitlines()[0]) / "auth.json"
        assert refresh_token_saved() == "r1"
        assert json.loads(kept.read_text())["tokens"]["refresh_token"] == "r2"
        assert str(kept) in unsaved.stderr

    # Stopped at the time limit, the runner still removes the copy of the login.
    saved_login.write_text(fresh)
    seen.unlink()
    hanging = subprocess.Popen(
        [sys.executable, runner], env=dict(env, FAKE_HANGS="1"), stderr=subprocess.DEVNULL
    )
    deadline = time.monotonic() + 20
    while not (seen.exists() and seen.read_text().strip()) and time.monotonic() < deadline:
        time.sleep(0.05)
    hanging.terminate()
    hanging.wait(timeout=20)
    assert not Path(seen.read_text().splitlines()[0]).exists()

    # Codex renews a login 5 minutes before its access token ends. A login it would renew
    # before the trial's time limit is not copied, and the agent never starts.
    ten_minute_trial = json.dumps({"timeout_secs": 600})
    refused_logins = {
        "token ends during the trial": login(
            token_ends_in=timedelta(minutes=12), renewed_ago=timedelta(days=1)
        ),
        "token already in its last 5 minutes": login(
            token_ends_in=timedelta(minutes=1), renewed_ago=timedelta(days=1)
        ),
        "no end date in the token and 9 days old": login(
            token_ends_in=None, renewed_ago=timedelta(days=9)
        ),
    }
    for case, too_short in refused_logins.items():
        assert run_codex(too_short, SIFT_CONFIG_JSON=ten_minute_trial).returncode == 75, case
        assert not seen.exists(), case
    # A login file that cannot be read as text is sift's failure to start, not the agent's.
    saved_login.write_bytes(b"\xff\xfe not text")
    seen.unlink(missing_ok=True)
    unreadable = subprocess.run([sys.executable, runner], env=env, capture_output=True, text=True)
    assert unreadable.returncode == 75 and not seen.exists()
    # The token's end date decides, not the login's age: Codex would not renew this one.
    old_but_valid = login(token_ends_in=timedelta(days=2), renewed_ago=timedelta(days=9))
    assert run_codex(old_but_valid, SIFT_CONFIG_JSON=ten_minute_trial).returncode == 0

    seen.unlink()
    _fake_agent_program(tmp_path / "bin", "pi", f"touch {str(seen)!r}")
    runner = str(REPO_ROOT / "snippets" / "runners" / "run-pi.py")
    refused = subprocess.run([sys.executable, runner], env=env, capture_output=True, text=True)
    assert refused.returncode == 75
    assert not seen.exists()


def test_isolated_opencode_starts_without_the_persons_setup(tmp_path: Path):
    """A person's own skill told an agent to stop and ask for a design approval, and 15 of
    17 trials that loaded it changed no file."""
    home = tmp_path / "home"
    for folder in (".config/opencode", ".config/git", ".local/share/opencode"):
        (home / folder).mkdir(parents=True)
    (home / ".config/opencode/opencode.json").write_text("{}")
    (home / ".config/git/config").write_text("the person's git settings")
    login = home / ".local/share/opencode/auth.json"
    login.write_text("old login")
    seen = tmp_path / "seen.json"
    # It renews the login the way opencode does, by writing into the file.
    _fake_agent_program(
        tmp_path / "bin",
        "opencode",
        f"{FAKE_OPENCODE_PATHS}\n"
        f"""{sys.executable} - <<'PY'
import json, os, pathlib
config, data = (pathlib.Path(os.environ[f"XDG_{{name}}_HOME"]) for name in ("CONFIG", "DATA"))
login = data / "opencode" / "auth.json"
json.dump(
    {{
        "opencode_home": os.environ["OPENCODE_TEST_HOME"],
        "home": os.environ["HOME"],
        "variables": sorted(name for name in os.environ if name.startswith("OPENCODE_")),
        "config": [path.name for path in (config / "opencode").iterdir()],
        "git": (config / "git" / "config").read_text(),
        "login": login.read_text(),
    }},
    open({str(seen)!r}, "w"),
)
login.write_text("renewed login")
PY""",
    )
    inherited = {
        name: value
        for name, value in os.environ.items()
        if not name.startswith(("XDG_", "OPENCODE_"))
    }
    env = dict(
        inherited,
        PATH=f"{tmp_path / 'bin'}{os.pathsep}{inherited['PATH']}",
        HOME=str(home),
        OPENCODE_CONFIG=str(home / "mine.json"),
        OPENCODE_API_KEY="a login",
        OPENCODE_ENABLE_EXA="1",
        SIFT_PASSTHROUGH_ENV="OPENCODE_ENABLE_EXA",
        SIFT_PROMPT="hi",
        SIFT_AGENT_SETTINGS="isolated",
        SIFT_RUN_DIR=str(tmp_path),
    )

    def run_opencode() -> subprocess.CompletedProcess[str]:
        runner = str(REPO_ROOT / "snippets" / "runners" / "run-opencode.py")
        return subprocess.run([sys.executable, runner], env=env, capture_output=True, text=True)

    isolated = run_opencode()
    assert isolated.returncode == 0, isolated.stderr
    started_with = json.loads(seen.read_text())
    trials_home = Path(started_with.pop("opencode_home"))
    assert trials_home != home and not trials_home.exists()
    assert started_with == {
        # git, uv and the like keep their own settings, or the agent's commands fail.
        "home": str(home),
        "git": "the person's git settings",
        "variables": ["OPENCODE_API_KEY", "OPENCODE_ENABLE_EXA", "OPENCODE_TEST_HOME"],
        "config": [],
        "login": "old login",
    }
    # The old login stops working once it is renewed, so the new one must not be lost.
    assert login.read_text() == "renewed login"
    assert (home / ".config/git/config").exists()
    reported = json.loads((tmp_path / "agent.json").read_text())
    assert (reported["settings"], reported["env_kept_out"]) == ("isolated", ["OPENCODE_CONFIG"])

    # A version that takes its home folder from somewhere else would load the skills again.
    seen.unlink()
    _fake_agent_program(
        tmp_path / "bin",
        "opencode",
        FAKE_OPENCODE_PATHS.replace("${OPENCODE_TEST_HOME:-$HOME}", "$HOME")
        + f"\ntouch {str(seen)!r}",
    )
    assert run_opencode().returncode == 75
    assert not seen.exists()


def test_claude_runner_rate_limit_exits_75(tmp_path: Path):
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    fake_claude = fake_bin / "claude"
    fake_claude.write_text("#!/usr/bin/env bash\necho 'HTTP 429 rate_limit_error' >&2\nexit 1\n")
    fake_claude.chmod(0o755)

    env = dict(os.environ)
    env["PATH"] = f"{fake_bin}:{env.get('PATH', '')}"
    env["ANTHROPIC_API_KEY"] = "dummy"
    env["SIFT_PROMPT"] = "hello"
    env["SIFT_RUN_DIR"] = str(tmp_path)
    res = subprocess.run(
        [sys.executable, str(REPO_ROOT / "snippets" / "runners" / "run-claude.py")],
        env=env,
        capture_output=True,
        text=True,
    )
    assert res.returncode == 75


def test_the_nix_wrapper_does_not_start_a_check_whose_workspace_has_no_flake(tmp_path: Path):
    # `nix develop` on the empty workspace of a check exits 1, the exit code of a
    # checker that failed the agent.
    res = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "snippets" / "sandboxes" / "nix-develop.py"),
            *("--mode", "checker", "--workspace", str(tmp_path), "--run-dir", str(tmp_path)),
            *("--", "true"),
        ],
        env={k: v for k, v in os.environ.items() if k != "SIFT_NIX_FLAKE"},
        capture_output=True,
        text=True,
    )

    assert res.returncode == 75
    assert "SIFT_NIX_FLAKE" in res.stderr


def test_docker_sandbox_keeps_exit_codes(tmp_path: Path):
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    docker_log = tmp_path / "docker.log"
    fake_docker = fake_bin / "docker"
    fake_docker.write_text(
        "#!/usr/bin/env bash\n"
        f"echo \"$1\" >> {str(docker_log)!r}\n"
        "if [[ \"$1\" == \"run\" ]]; then\n"
        "  exit \"${FAKE_DOCKER_RC:-0}\"\n"
        "fi\n"
        "exit 0\n"
    )
    fake_docker.chmod(0o755)

    ws = tmp_path / "ws"
    ws.mkdir()
    rdir = tmp_path / "run"
    rdir.mkdir()

    env = dict(os.environ)
    env["PATH"] = f"{fake_bin}:{env.get('PATH', '')}"
    env["SIFT_DOCKER_IMAGE"] = "my-agent-image:latest"
    env["FAKE_DOCKER_RC"] = "42"
    res = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "snippets" / "sandboxes" / "docker.py"),
            "--mode",
            "runner",
            "--workspace",
            str(ws),
            "--run-dir",
            str(rdir),
            "--",
            "echo",
            "hi",
        ],
        env=env,
        capture_output=True,
        text=True,
    )
    assert res.returncode == 42
    logged = docker_log.read_text().splitlines()
    assert "run" in logged and "rm" in logged

    # Runner mode without SIFT_DOCKER_IMAGE must exit 75
    env_no_img = dict(os.environ)
    env_no_img["PATH"] = f"{fake_bin}:{env_no_img.get('PATH', '')}"
    env_no_img.pop("SIFT_DOCKER_IMAGE", None)
    res_no_img = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "snippets" / "sandboxes" / "docker.py"),
            "--mode",
            "runner",
            "--workspace",
            str(ws),
            "--run-dir",
            str(rdir),
            "--",
            "echo",
            "hi",
        ],
        env=env_no_img,
        capture_output=True,
        text=True,
    )
    assert res_no_img.returncode == 75
    assert "SIFT_DOCKER_IMAGE is required" in res_no_img.stderr


def test_docker_checker_mode_disables_network(tmp_path: Path):
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    args_log = tmp_path / "docker_args.log"
    fake_docker = fake_bin / "docker"
    fake_docker.write_text(
        "#!/usr/bin/env bash\n"
        "if [[ \"$1\" == \"run\" ]]; then\n"
        f"  printf '%s\\n' \"$@\" > {str(args_log)!r}\n"
        "fi\n"
        "exit 0\n"
    )
    fake_docker.chmod(0o755)

    env = dict(os.environ)
    env["PATH"] = f"{fake_bin}:{env.get('PATH', '')}"
    env["SIFT_DOCKER_IMAGE"] = "my-agent-image:latest"

    for mode, offline in (("checker", True), ("runner", False)):
        res = subprocess.run(
            [
                sys.executable,
                str(REPO_ROOT / "snippets" / "sandboxes" / "docker.py"),
                "--mode",
                mode,
                "--workspace",
                str(tmp_path),
                "--run-dir",
                str(tmp_path),
                "--",
                "true",
            ],
            env=env,
            capture_output=True,
            text=True,
        )
        assert res.returncode == 0, res.stderr
        logged = args_log.read_text(encoding="utf-8").splitlines()
        # Docker reads options only before the image; later words go to the container.
        options = logged[: logged.index("my-agent-image:latest")]
        assert ("--network=none" in options) is offline, mode


def test_init_names_an_eval_after_its_folder(tmp_path: Path):
    for folder in ("orders", "billing", "not a name"):
        assert main(["init", str(tmp_path / folder)]) == 0

    # Two evals scaffolded side by side must differ: `sift serve` refuses a shared name.
    assert load_suite(tmp_path / "orders").name == "orders"
    assert load_suite(tmp_path / "billing").name == "billing"
    # A folder name that is no valid eval name keeps the template's.
    assert load_suite(tmp_path / "not a name").name == "my-coding-eval"


def test_init_writes_a_grader_that_guards_hidden_tests(tmp_path: Path):
    assert main(["init", str(tmp_path / "orders")]) == 0

    types = [check.type for check in load_suite(tmp_path / "orders").graders["default"].checks]
    assert "overlay_guard" in types


def test_bundled_templates_load_cleanly_via_load_suite():
    for template_name in ("coding-agent", "python-agent"):
        tdir = REPO_ROOT / "snippets" / "templates" / template_name
        assert tdir.is_dir(), f"Missing template dir: {tdir}"
        suite = load_suite(tdir)
        assert suite.tasks
        assert suite.configs
        assert suite.graders


def test_gate_allow_ungraded_and_stale_flags(tmp_path: Path):
    suite_dir = tmp_path / "evals"
    assert main(["init", str(suite_dir), "--template", "coding-agent"]) == 0

    fx = tmp_path / "fixture"
    fx.mkdir()
    (fx / "hello.txt").write_text("hi\n")

    runner = suite_dir / "mock_agent.py"
    runner.write_text(f"#!{sys.executable}\nprint('ok')\n")
    runner.chmod(runner.stat().st_mode | stat.S_IEXEC)

    (suite_dir / "tasks" / "example.toml").write_text(
        f'name = "t1"\nprompt = "Say hi"\nworkspace = "{fx.as_posix()}"\n'
    )
    (suite_dir / "configs" / "default.toml").write_text(
        'name = "default"\nrunner = "../mock_agent.py"\n'
    )

    # Run once WITHOUT grading -> 1 ungraded run, 0 graded
    assert main(["run", str(suite_dir), "-n", "1"]) == 0
    assert main(["gate", str(suite_dir), "--min-trials", "0"]) == 1
    assert main(["gate", str(suite_dir), "--min-trials", "0", "--allow-ungraded", "1"]) == 0

    # Grade, then mutate grader so grade becomes stale
    assert main(["grade", str(suite_dir)]) == 0
    (suite_dir / "graders" / "default.toml").write_text(
        'name = "default"\n\n'
        '[[checks]]\nname = "dg"\ntype = "diff_guard"\nanti_cheat = true\nrequired = true\n\n'
        '[[checks]]\nname = "out"\ntype = "output"\ncontains = ["ok"]\n'
    )
    assert main(["gate", str(suite_dir), "--min-trials", "1"]) == 1
    assert main(["gate", str(suite_dir), "--min-trials", "1", "--allow-stale", "1"]) == 0


def test_compare_fails_when_the_judge_answers_for_no_pair(tmp_path: Path, capsys):
    suite_dir = tmp_path / "evals"
    assert main(["init", str(suite_dir), "--template", "coding-agent"]) == 0
    (suite_dir / "configs" / "other.toml").write_text('name = "other"\nrunner = "echo"\n')
    assert main(["run", str(suite_dir), "-c", "default", "-c", "other"]) == 0
    capsys.readouterr()

    # Port 1 refuses the connection.
    command = ["compare", str(suite_dir), "--config-a", "default", "--config-b", "other"]
    assert main([*command, "--endpoint", "http://127.0.0.1:1/x"]) == 1
    assert "no pair was judged" in capsys.readouterr().err


def test_gate_without_config_takes_the_default_or_exits_2(tmp_path: Path, capsys):
    suite_dir = tmp_path / "evals"
    assert main(["init", str(suite_dir), "--template", "coding-agent"]) == 0
    for name in ("b", "c"):
        (suite_dir / "configs" / f"{name}.toml").write_text(f'name = "{name}"\nrunner = "echo"\n')
    assert main(["run", str(suite_dir), "-c", "b", "-c", "c", "-g"]) == 0
    capsys.readouterr()

    assert main(["gate", str(suite_dir)]) == 2
    captured = capsys.readouterr()
    assert "pass -c/--config" in captured.err
    assert "GATE" not in captured.out + captured.err

    assert main(["gate", str(suite_dir), "--json"]) == 2
    assert json.loads(capsys.readouterr().out)["error"]["kind"] == "invalid"

    eval_toml = suite_dir / "eval.toml"
    eval_toml.write_text(eval_toml.read_text().replace('default_config = "default"', 'default_config = "c"'))
    assert main(["gate", str(suite_dir), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["config"] == "c"


def test_docker_missing_and_multiline_prompt(
    tmp_path: Path,
):
    docker_py = REPO_ROOT / "snippets" / "sandboxes" / "docker.py"
    empty_bin = tmp_path / "empty_bin"
    empty_bin.mkdir()
    ws = tmp_path / "ws"
    ws.mkdir()
    rdir = tmp_path / "run"
    rdir.mkdir()

    # (a) Missing docker binary -> exit 75 (EX_TEMPFAIL)
    res_missing = subprocess.run(
        [
            sys.executable,
            str(docker_py),
            "--mode",
            "runner",
            "--workspace",
            str(ws),
            "--run-dir",
            str(rdir),
            "--",
            "echo",
            "hi",
        ],
        env={"PATH": str(empty_bin)},
        capture_output=True,
        text=True,
    )
    assert res_missing.returncode == 75
    assert "docker not found" in res_missing.stderr

    # (b) Multi-line SIFT_PROMPT containing "\nSIFT_FAKE=1" must NOT pass "-e SIFT_FAKE"
    fake_bin = tmp_path / "fake_bin"
    fake_bin.mkdir()
    args_log = tmp_path / "docker_args.log"
    fake_docker = fake_bin / "docker"
    fake_docker.write_text(
        "#!/usr/bin/env bash\n"
        "if [[ \"$1\" == \"run\" ]]; then\n"
        f"  printf '%s\\n' \"$@\" > {str(args_log)!r}\n"
        "fi\n"
        "exit 0\n"
    )
    fake_docker.chmod(0o755)

    env = dict(os.environ)
    env["PATH"] = f"{fake_bin}:{env.get('PATH', '')}"
    env["SIFT_DOCKER_IMAGE"] = "my-agent-image:latest"
    env["SIFT_PROMPT"] = "Fix the bug\nSIFT_FAKE=1\nThanks"
    env.pop("SIFT_FAKE", None)

    res_multi = subprocess.run(
        [
            sys.executable,
            str(docker_py),
            "--mode",
            "runner",
            "--workspace",
            str(ws),
            "--run-dir",
            str(rdir),
            "--",
            "echo",
            "hi",
        ],
        env=env,
        capture_output=True,
        text=True,
    )
    assert res_multi.returncode == 0
    logged_args = args_log.read_text(encoding="utf-8").splitlines()
    assert "SIFT_PROMPT" in logged_args
    assert "SIFT_FAKE" not in logged_args
    assert f"{rdir}:/sift-run" in logged_args
    assert "SIFT_RUN_DIR=/sift-run" in logged_args


def test_runner_scripts_flags_and_exit_75(tmp_path: Path):
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    args_log = tmp_path / "args.log"
    stdin_log = tmp_path / "stdin.log"

    for name in ("claude", "codex", "pi", "opencode"):
        script = fake_bin / name
        script.write_text(
            "#!/usr/bin/env bash\n"
            f"printf '%s\\n' \"$@\" > {str(args_log)!r}\n"
            f"cat > {str(stdin_log)!r}\n"
            "if [[ -n \"${FAKE_STDOUT:-}\" ]]; then printf '%s\\n' \"$FAKE_STDOUT\"; fi\n"
            "if [[ -n \"${FAKE_STDERR:-}\" ]]; then printf '%s\\n' \"$FAKE_STDERR\" >&2; fi\n"
            "exit \"${FAKE_RC:-0}\"\n"
        )
        script.chmod(0o755)

    base_env = dict(os.environ)
    base_env["PATH"] = f"{fake_bin}:{base_env.get('PATH', '')}"
    base_env["ANTHROPIC_API_KEY"] = "dummy"
    base_env["OPENAI_API_KEY"] = "dummy"
    base_env["SIFT_PROMPT"] = "fix it"

    # (a) Verify required CLI flags for all three runners
    env_claude = dict(base_env)
    env_claude["SIFT_CLAUDE_ALLOWED_TOOLS"] = "Read,Edit"
    res = subprocess.run(
        [sys.executable, str(REPO_ROOT / "snippets" / "runners" / "run-claude.py")],
        env=env_claude,
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0
    claude_args = args_log.read_text(encoding="utf-8").splitlines()
    assert claude_args[claude_args.index("--permission-mode") + 1] == "bypassPermissions"
    assert claude_args[claude_args.index("--allowedTools") + 1] == "Read,Edit"

    res = subprocess.run(
        [sys.executable, str(REPO_ROOT / "snippets" / "runners" / "run-codex.py")],
        env=base_env,
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0
    codex_args = args_log.read_text(encoding="utf-8").splitlines()
    assert "--ephemeral" in codex_args
    assert codex_args[codex_args.index("--sandbox") + 1] == "workspace-write"

    res = subprocess.run(
        [sys.executable, str(REPO_ROOT / "snippets" / "runners" / "run-pi.py")],
        env=base_env,
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0
    pi_args = args_log.read_text(encoding="utf-8").splitlines()
    assert "--no-session" in pi_args

    # A config's reasoning_effort reaches each program under that program's own flag.
    effort_flags = {
        "run-claude.py": ["--effort", "high"],
        "run-codex.py": ["-c", "model_reasoning_effort=high"],
        "run-pi.py": ["--thinking", "high"],
        "run-opencode.py": ["--variant", "high"],
    }
    for runner_name, flag in effort_flags.items():
        runner_path = str(REPO_ROOT / "snippets" / "runners" / runner_name)
        env_effort = dict(base_env, SIFT_REASONING_EFFORT="high")
        res = subprocess.run([sys.executable, runner_path], env=env_effort, capture_output=True, text=True)
        assert res.returncode == 0
        logged = args_log.read_text(encoding="utf-8").splitlines()
        assert logged[logged.index(flag[0]) + 1] == flag[1], runner_name

        res = subprocess.run([sys.executable, runner_path], env=base_env, capture_output=True, text=True)
        assert flag[0] not in args_log.read_text(encoding="utf-8").splitlines(), runner_name

    # The prompt travels on stdin, never argv, and a missing SIFT_PROMPT is a config error.
    tricky_prompt = 'say "hi" & echo %PATH%'
    for runner_name in ("run-claude.py", "run-codex.py", "run-pi.py", "run-opencode.py"):
        runner_path = str(REPO_ROOT / "snippets" / "runners" / runner_name)
        env_prompt = dict(base_env, SIFT_PROMPT=tricky_prompt)
        res = subprocess.run([sys.executable, runner_path], env=env_prompt, capture_output=True, text=True)
        assert res.returncode == 0
        assert stdin_log.read_text(encoding="utf-8") == tricky_prompt
        assert tricky_prompt not in args_log.read_text(encoding="utf-8")

        env_no_prompt = {k: v for k, v in base_env.items() if k != "SIFT_PROMPT"}
        res = subprocess.run([sys.executable, runner_path], env=env_no_prompt, capture_output=True, text=True)
        assert res.returncode == 2
        assert "SIFT_PROMPT is not set" in res.stderr

    opencode_path = str(REPO_ROOT / "snippets" / "runners" / "run-opencode.py")

    def run_opencode(**env: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, opencode_path], env=dict(base_env, **env), capture_output=True, text=True
        )

    assert run_opencode(SIFT_MODEL="provider/model-x").returncode == 0
    opencode_args = args_log.read_text(encoding="utf-8").splitlines()
    assert opencode_args[:3] == ["run", "--format", "json"]
    assert "--auto" in opencode_args
    assert opencode_args[opencode_args.index("--model") + 1] == "provider/model-x"
    # opencode takes its folder from PWD, which a caller can leave pointing elsewhere.
    assert opencode_args[opencode_args.index("--dir") + 1] == os.getcwd()
    assert run_opencode(SIFT_OPENCODE_AUTO="0").returncode == 0
    assert "--auto" not in args_log.read_text(encoding="utf-8").splitlines()

    # opencode reports a provider failure as an error event. These three are real output
    # of opencode 1.18.33: a rate limit, Google refusing a key (status 400), and no connection.
    provider_failures = [
        {"message": "nope", "statusCode": 429, "isRetryable": True},
        {"message": "API key not valid. Please pass a valid API key.", "statusCode": 400},
        {"message": "Cannot connect to API: Unable to connect.", "isRetryable": True},
    ]
    for data in provider_failures:
        event = {"type": "error", "sessionID": "ses_1", "error": {"name": "APIError", "data": data}}
        res = run_opencode(FAKE_RC="1", FAKE_STDOUT=json.dumps(event))
        assert res.returncode == 75, data
    # A saved login that cannot be renewed, also real output: no model was called.
    bad_login = {"name": "UnknownError", "data": {"message": "Token refresh failed: 401"}}
    event = {"type": "error", "sessionID": "ses_1", "error": bad_login}
    assert run_opencode(FAKE_RC="1", FAKE_STDOUT=json.dumps(event)).returncode == 75

    # What the agent itself ran into is the agent's failure, not a reason to retry.
    failed_tool = {
        "type": "tool_use",
        "part": {"tool": "bash", "state": {"status": "error", "error": "HTTP 401 unauthorized"}},
    }
    assert run_opencode(FAKE_RC="1", FAKE_STDOUT=json.dumps(failed_tool)).returncode == 1
    rejected = "! permission requested: bash (curl -H 'x-rate-limit: 1' host); auto-rejecting"
    assert run_opencode(FAKE_RC="1", FAKE_STDERR=rejected).returncode == 1

    # (b) Stdout JSON rate_limit_error with exit 1 -> exit 75, and bare "429" -> stays exit 1
    for runner_name in ("run-claude.py", "run-codex.py", "run-pi.py"):
        runner_path = str(REPO_ROOT / "snippets" / "runners" / runner_name)

        env_rl = dict(base_env)
        env_rl["FAKE_RC"] = "1"
        env_rl["FAKE_STDOUT"] = '{"type":"error","error":{"type":"rate_limit_error"}}'
        res_rl = subprocess.run([sys.executable, runner_path], env=env_rl, capture_output=True, text=True)
        assert res_rl.returncode == 75, f"{runner_name} should exit 75 on stdout rate_limit_error"

        env_bare = dict(base_env)
        env_bare["FAKE_RC"] = "1"
        env_bare["FAKE_STDOUT"] = "line 429 failed"
        env_bare["FAKE_STDERR"] = "test assertion at line 401 failed"
        res_bare = subprocess.run([sys.executable, runner_path], env=env_bare, capture_output=True, text=True)
        assert res_bare.returncode == 1, f"{runner_name} must not exit 75 on bare 429/401"

    # (c) Auth/rate-limit strings inside tool outputs/transcripts must NOT trigger exit 75;
    # only terminal error/result events trigger exit 75.
    transcript_cases = [
        (
            "run-claude.py",
            "\n".join(
                [
                    json.dumps(
                        {
                            "type": "user",
                            "message": {
                                "content": [
                                    {
                                        "type": "tool_result",
                                        "content": "HTTP 429 rate_limit_error too many requests unauthorized",
                                    }
                                ]
                            },
                        }
                    ),
                    json.dumps({"type": "result", "is_error": True, "result": "unit tests failed"}),
                ]
            ),
            json.dumps({"type": "result", "is_error": True, "result": "HTTP 429 rate_limit_error"}),
        ),
        (
            "run-codex.py",
            json.dumps(
                {
                    "type": "item.completed",
                    "item": {
                        "type": "command_execution",
                        "aggregated_output": "HTTP 429 rate_limit_error unauthorized too many requests",
                    },
                }
            ),
            json.dumps({"type": "turn.failed", "error": {"message": "HTTP 429 rate limit exceeded"}}),
        ),
        (
            "run-pi.py",
            "\n".join(
                [
                    json.dumps(
                        {
                            "type": "message_end",
                            "message": {
                                "role": "toolResult",
                                "content": "HTTP 429 rate_limit_error unauthorized too many requests",
                            },
                        }
                    ),
                    json.dumps(
                        {
                            "type": "message_end",
                            "message": {"role": "assistant", "stopReason": "stop", "content": []},
                        }
                    ),
                ]
            ),
            json.dumps(
                {
                    "type": "message_end",
                    "message": {
                        "role": "assistant",
                        "stopReason": "error",
                        "errorMessage": "HTTP 429 rate_limit_error",
                    },
                }
            ),
        ),
    ]
    for runner_name, transcript_only_stdout, terminal_err_stdout in transcript_cases:
        runner_path = str(REPO_ROOT / "snippets" / "runners" / runner_name)

        env_tr = dict(base_env)
        env_tr["FAKE_RC"] = "1"
        env_tr["FAKE_STDOUT"] = transcript_only_stdout
        res_tr = subprocess.run([sys.executable, runner_path], env=env_tr, capture_output=True, text=True)
        assert res_tr.returncode == 1, f"{runner_name} falsely matched tool output as exit 75"

        env_term = dict(base_env)
        env_term["FAKE_RC"] = "1"
        env_term["FAKE_STDOUT"] = terminal_err_stdout
        res_term = subprocess.run([sys.executable, runner_path], env=env_term, capture_output=True, text=True)
        assert res_term.returncode == 75, f"{runner_name} missed terminal error event exit 75"


def test_json_output_from_run_to_inspect(tmp_path: Path, capsys):
    suite_dir = tmp_path / "evals"
    assert main(["init", str(suite_dir), "--template", "coding-agent"]) == 0
    capsys.readouterr()

    assert main(["run", str(suite_dir), "-n", "2", "--json"]) == 0
    ran = json.loads(capsys.readouterr().out)
    assert (ran["executed"], ran["ok"]) == (2, 2)
    trial_dir = ran["trials"][0]["dir"]

    assert main(["grade", str(suite_dir), "--json"]) == 0
    graded = json.loads(capsys.readouterr().out)
    assert graded["graded"] == 2
    assert {g["verdict"] for g in graded["grades"]} == {"pass"}

    assert main(["inspect", trial_dir, "--json"]) == 0
    inspected = json.loads(capsys.readouterr().out)
    assert inspected["run"]["status"] == "ok"
    assert inspected["grades"]["default"]["verdict"] == "pass"
    assert inspected["grades"]["default"]["graded_verdict"]["verdict"] == "pass"

    assert main(["gate", str(suite_dir), "--min-pass-rate", "1.1", "--json"]) == 1
    captured = capsys.readouterr()
    gate = json.loads(captured.out)
    assert gate["passed"] is False
    assert gate["reasons"]

