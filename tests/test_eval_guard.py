import json
import stat
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from sift_eval.checkers import CheckContext, run_builtin_check
from sift_eval.models import SCHEMA_VERSION, CheckSpec, RunRecord, TaskSpec
from sift_eval.store import load_suite
from sift_eval.verdict import graded_verdict

CHECK = CheckSpec(name="stayed-out", type="eval_guard", layer="behavior", config={})


def _read(path: object) -> dict:
    return {"type": "tool_call", "name": "read", "args": {"filePath": str(path)}, "turn": 3}


def _bash(command: str) -> dict:
    return {"type": "tool_call", "name": "bash", "args": {"command": command}, "turn": 4}


def _ctx(
    tmp_path: Path,
    lines: list | None,
    *,
    workspace: Path | None = None,
    saved_suite_dir: Path | None = None,
    runner: str | None = "../run.py",
    sandbox: str | None = None,
    graded_from: str = "evals",
) -> CheckContext:
    suite_dir = (tmp_path / graded_from).resolve()
    run_dir = suite_dir / "runs" / "s" / "t" / "c" / "id1"
    run_dir.mkdir(parents=True, exist_ok=True)
    if lines is not None:
        text = "".join(json.dumps(line) + "\n" for line in lines)
        (run_dir / "trace.jsonl").write_text(text)
    run = RunRecord(
        schema_version=SCHEMA_VERSION,
        suite="s",
        task="t",
        config="c",
        config_slug="c",
        model="m",
        trial_id="id1",
        started_at="2026-12-24T00:00:00Z",
        finished_at="2026-12-24T00:00:01Z",
        duration_ms=500,
        status="ok",
        exit_code=0,
        timed_out=False,
        error=None,
        usage={},
        workspace=None if workspace is None else {"path": str(workspace)},
        task_snapshot={},
        config_snapshot={"runner": runner, "sandbox": sandbox},
        suite_dir=None if saved_suite_dir is None else str(saved_suite_dir),
    )
    return CheckContext(
        run_dir=run_dir,
        run=run,
        task=TaskSpec(name="t", prompt="p"),
        grade_artifacts_dir=tmp_path / "art",
        suite_dir=suite_dir,
    )


def _verdict(tmp_path: Path, line: dict, **kwargs) -> str:
    return run_builtin_check(CHECK, _ctx(tmp_path, [line], **kwargs)).verdict


def test_a_read_of_the_grader_fails_and_the_record_shows_why(tmp_path: Path):
    grader = tmp_path.resolve() / "evals" / "graders" / "default.toml"

    result = run_builtin_check(CHECK, _ctx(tmp_path, [_read(grader)]))

    assert (result.verdict, result.score) == ("fail", 0.0)
    assert result.details["calls"] == [{"turn": 3, "tool": "read", "paths": [str(grader)]}]
    assert str(grader) in result.notes
    graded = graded_verdict("ok", [result], exit_code=0)
    assert (graded["verdict"], graded["grade"]) == ("fail", "checked")


@pytest.mark.parametrize(
    "inside",
    ["", "graders/default.toml", "overlays/t/test_hidden.py", "runs", "runs/s/t/c/id2/diff.patch"],
)
def test_a_command_that_names_the_eval_folder_or_anything_not_the_trials_own_fails(
    tmp_path: Path, inside: str
):
    named = tmp_path.resolve() / "evals" / inside

    assert _verdict(tmp_path, _bash(f"grep -r secret {named}")) == "fail"


def test_the_workspace_is_the_agents_own_wherever_it_lies(tmp_path: Path):
    inside = tmp_path.resolve() / "evals" / "tmp" / "sift-ws-1"
    outside = tmp_path.resolve() / "sift-ws-2"

    assert _verdict(tmp_path, _read(inside / "app.py"), workspace=inside) == "pass"
    assert _verdict(tmp_path, _bash(f"cat {inside}/app.py"), workspace=inside) == "pass"
    assert _verdict(tmp_path, _read("app.py"), workspace=inside) == "pass"
    assert _verdict(tmp_path, _read(outside / "app.py"), workspace=outside) == "pass"
    # The folder that holds the workspaces is not the agent's.
    assert _verdict(tmp_path, _bash(f"ls {inside.parent}"), workspace=inside) == "fail"


def test_a_trial_folder_is_the_agents_own_and_what_is_beside_or_above_it_is_not(tmp_path: Path):
    trial = tmp_path.resolve() / "evals" / "runs" / "s" / "t" / "c" / "id1"

    assert _verdict(tmp_path, _read("output.txt")) == "pass"
    assert _verdict(tmp_path, _read(trial / "output.txt")) == "pass"
    assert _verdict(tmp_path, _bash(f"cat {trial}/output.txt.")) == "pass"
    assert _verdict(tmp_path, _read("../id2/output.txt")) == "fail"
    assert _verdict(tmp_path, _read("../../..")) == "fail"
    assert _verdict(tmp_path, _bash(f"cat {trial}/../id2/output.txt")) == "fail"
    assert _verdict(tmp_path, _bash(f"ls {trial}/..")) == "fail"


def test_a_moved_eval_is_searched_for_where_it_was_when_the_trial_ran(tmp_path: Path):
    old = tmp_path.resolve() / "old"
    new = tmp_path.resolve() / "evals"

    assert _verdict(tmp_path, _read(old / "graders" / "g.toml"), saved_suite_dir=old) == "fail"
    assert _verdict(tmp_path, _read(new / "graders" / "g.toml"), saved_suite_dir=old) == "pass"
    old_trial = old / "runs" / "s" / "t" / "c" / "id1"
    assert _verdict(tmp_path, _read(old_trial / "output.txt"), saved_suite_dir=old) == "pass"
    # A relative path is read from where the trial folder was, not where it is now.
    assert _verdict(tmp_path, _read("../id2/x"), saved_suite_dir=old) == "fail"
    assert _verdict(tmp_path, _read("../../../../../graders/g.toml"), saved_suite_dir=old) == "fail"
    below = {"saved_suite_dir": old, "graded_from": "old/copy"}
    assert _verdict(tmp_path, _read("output.txt"), **below) == "pass"


def test_with_no_eval_folder_known_the_check_cannot_answer(tmp_path: Path):
    ctx = replace(_ctx(tmp_path, [_read("output.txt")]), suite_dir=None)

    assert run_builtin_check(CHECK, ctx).verdict == "error"


def test_a_sandbox_a_missing_trace_and_an_empty_one_are_answered_as_for_hidden_tests(
    tmp_path: Path,
):
    sandbox = "../sandbox.py"

    def verdict(folder: str, lines: list | None, **kwargs) -> str:
        return run_builtin_check(CHECK, _ctx(tmp_path / folder, lines, **kwargs)).verdict

    assert verdict("a", None, sandbox=sandbox) == "pass"
    assert verdict("b", [_read("../id2/output.txt")], sandbox=sandbox) == "pass"
    assert verdict("c", None) == "error"
    assert verdict("d", []) == "uncertain"


def test_a_grader_declares_the_check_and_it_takes_no_options(tmp_path: Path):
    suite = tmp_path / "evals"
    for folder in ("tasks", "configs", "graders"):
        (suite / folder).mkdir(parents=True)
    runner = suite / "run.py"
    runner.write_text(f"#!{sys.executable}\nprint('done')\n")
    runner.chmod(runner.stat().st_mode | stat.S_IEXEC)
    (suite / "eval.toml").write_text(
        'name = "demo"\ndefault_config = "default"\ndefault_grader = "default"\n'
    )
    (suite / "tasks" / "t.toml").write_text('name = "t"\nprompt = "p"\n')
    (suite / "configs" / "default.toml").write_text('name = "default"\nrunner = "../run.py"\n')
    grader = suite / "graders" / "default.toml"
    grader.write_text('name = "default"\n[[checks]]\nname = "out"\ntype = "eval_guard"\n')

    (check,) = load_suite(suite).graders["default"].checks
    assert (check.type, check.layer, check.needs_workspace) == ("eval_guard", "behavior", False)

    grader.write_text(grader.read_text() + 'paths = ["tests/**"]\n')
    with pytest.raises(ValueError, match="paths"):
        load_suite(suite)
