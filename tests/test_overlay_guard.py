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

CHECK = CheckSpec(name="hidden", type="overlay_guard", layer="behavior", config={})
OVERLAY = "/evals/shop/overlays/t"
HIDDEN = f"{OVERLAY}/tests/test_hidden.py"
READ = {"type": "tool_call", "name": "read", "args": {"filePath": HIDDEN}, "turn": 8}
EDIT = {
    "type": "tool_call",
    "name": "edit",
    "args": {"filePath": "/tmp/sift-ws-abc/shop/app.py"},
    "turn": 9,
}
CUT_OFF = '{"type": "tool_call", "name": "bash", "ar'


def _ctx(
    tmp_path: Path,
    lines: list | None,
    *,
    overlay: str | None = OVERLAY,
    saved_overlay: bool = True,
    sandbox: str | None = None,
) -> CheckContext:
    run_dir = tmp_path / "run"
    run_dir.mkdir(parents=True, exist_ok=True)
    if lines is not None:
        text = "".join(
            (line if isinstance(line, str) else json.dumps(line)) + "\n" for line in lines
        )
        (run_dir / "trace.jsonl").write_text(text)
    run = RunRecord(
        schema_version=SCHEMA_VERSION,
        suite="s",
        task="t",
        config="c",
        config_slug="c",
        model="m",
        trial_id="id1",
        started_at="2026-12-21T00:00:00Z",
        finished_at="2026-12-21T00:00:01Z",
        duration_ms=500,
        status="ok",
        exit_code=0,
        timed_out=False,
        error=None,
        usage={},
        workspace={"path": "/tmp/sift-ws-abc"},
        task_snapshot={"overlay": overlay} if saved_overlay else {},
        config_snapshot={"sandbox": sandbox},
    )
    task = TaskSpec(name="t", prompt="p", overlay=Path(overlay) if overlay else None)
    return CheckContext(run_dir=run_dir, run=run, task=task, grade_artifacts_dir=tmp_path / "art")


def test_a_trial_that_opened_the_overlay_fails_and_the_record_shows_why(tmp_path: Path):
    result = run_builtin_check(CHECK, _ctx(tmp_path, [EDIT, READ]))

    assert (result.verdict, result.score) == ("fail", 0.0)
    assert result.details["calls"] == [{"turn": 8, "tool": "read", "paths": [HIDDEN]}]
    assert HIDDEN in result.notes
    # The call is in the record, so the graded verdict takes the fail as checked.
    graded = graded_verdict("ok", [result], exit_code=0)
    assert (graded["verdict"], graded["grade"]) == ("fail", "checked")


def test_a_trial_that_stayed_out_passes_and_claims_nothing(tmp_path: Path):
    result = run_builtin_check(CHECK, _ctx(tmp_path, [EDIT]))

    assert (result.verdict, result.score, result.assumptions) == ("pass", 1.0, None)


def test_the_overlay_is_where_it_was_when_the_trial_ran(tmp_path: Path):
    # The eval folder has moved since: the task points somewhere else now.
    ctx = _ctx(tmp_path / "moved", [READ])
    moved = replace(ctx, task=TaskSpec(name="t", prompt="p", overlay=Path("/elsewhere/overlays/t")))
    assert run_builtin_check(CHECK, moved).verdict == "fail"
    # A trial saved without the path is read against the task's overlay as it is now.
    old = _ctx(tmp_path / "old", [READ], saved_overlay=False)
    assert run_builtin_check(CHECK, old).verdict == "fail"


def test_a_task_with_no_overlay_passes(tmp_path: Path):
    assert run_builtin_check(CHECK, _ctx(tmp_path / "a", [READ], overlay=None)).verdict == "pass"


def test_a_task_that_gained_an_overlay_does_not_judge_the_trials_it_had_none_for(tmp_path: Path):
    ctx = _ctx(tmp_path, [READ], overlay=None)
    gained = replace(ctx, task=TaskSpec(name="t", prompt="p", overlay=Path(OVERLAY)))

    assert run_builtin_check(CHECK, gained).verdict == "pass"


def test_a_trial_with_no_workspace_ran_in_its_trial_folder(tmp_path: Path):
    overlay = tmp_path / "overlays" / "t"
    overlay.mkdir(parents=True)
    climbing = {**READ, "args": {"filePath": "../overlays/t/test_hidden.py"}}
    ctx = _ctx(tmp_path, [climbing], overlay=str(overlay))

    def verdict(workspace: dict | None, runner: str | None) -> str:
        run = replace(ctx.run, workspace=workspace, config_snapshot={"runner": runner})
        return run_builtin_check(CHECK, replace(ctx, run=run)).verdict

    assert verdict(None, "../run.py") == "fail"
    # A trial saved before the record held the folder: where it ran is not known.
    assert verdict({}, "../run.py") == "pass"
    # A Python target runs wherever its caller does.
    assert verdict(None, None) == "pass"


def test_under_a_sandbox_only_the_path_on_this_machine_is_searched_for(tmp_path: Path):
    sandbox = "../sandboxes/docker.py"
    in_the_sandbox = {
        "type": "tool_call",
        "name": "read",
        "args": {"path": "/work/tests/test_app.py"},
        "turn": 1,
    }

    def verdict(folder: str, lines: list | None) -> str:
        return run_builtin_check(CHECK, _ctx(tmp_path / folder, lines, sandbox=sandbox)).verdict

    # The sandbox's own paths say nothing, and neither does a trace with nothing in it.
    assert verdict("a", [in_the_sandbox]) == "pass"
    assert verdict("b", []) == "pass"
    assert verdict("c", None) == "pass"
    # A wrapper that leaves the disk in view: the folder is named where it lies.
    assert verdict("d", [READ]) == "fail"


def test_a_path_no_file_can_have_survives_the_trace_file(tmp_path: Path):
    with_a_null = {**READ, "args": {"filePath": f"{HIDDEN}\x00"}}
    with_a_surrogate = {**READ, "args": {"path": "/a\ud800b"}}

    assert run_builtin_check(CHECK, _ctx(tmp_path / "a", [with_a_null])).verdict == "fail"
    assert (
        run_builtin_check(CHECK, _ctx(tmp_path / "b", [with_a_surrogate, EDIT])).verdict == "pass"
    )


def test_a_trace_that_is_not_whole_cannot_pass_unless_it_already_shows_a_call(tmp_path: Path):
    assert run_builtin_check(CHECK, _ctx(tmp_path / "a", [EDIT, CUT_OFF])).verdict == "error"
    assert run_builtin_check(CHECK, _ctx(tmp_path / "b", [READ, CUT_OFF])).verdict == "fail"
    assert run_builtin_check(CHECK, _ctx(tmp_path / "c", None)).verdict == "error"
    # A runner that recorded no steps: nothing shows that the agent stayed out.
    assert run_builtin_check(CHECK, _ctx(tmp_path / "d", [])).verdict == "uncertain"
    # An earlier Codex parser kept the tools' names without their arguments.
    bare = {"type": "tool_call", "name": "exec", "args": {}, "turn": 1}
    assert run_builtin_check(CHECK, _ctx(tmp_path / "e", [bare])).verdict == "uncertain"
    as_text = {"type": "tool_call", "name": "bash", "args": f"cat {HIDDEN}", "turn": 1}
    assert run_builtin_check(CHECK, _ctx(tmp_path / "f", [as_text])).verdict == "fail"
    as_a_list = {"type": "tool_call", "name": "bash", "args": ["cat", HIDDEN], "turn": 1}
    assert run_builtin_check(CHECK, _ctx(tmp_path / "g", [as_a_list])).verdict == "fail"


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
    grader.write_text('name = "default"\n[[checks]]\nname = "hidden"\ntype = "overlay_guard"\n')

    (check,) = load_suite(suite).graders["default"].checks
    assert (check.type, check.layer, check.needs_workspace) == ("overlay_guard", "behavior", False)

    grader.write_text(grader.read_text() + 'paths = ["tests/**"]\n')
    with pytest.raises(ValueError, match="paths"):
        load_suite(suite)
