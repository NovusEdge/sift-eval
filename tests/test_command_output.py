import sys
from pathlib import Path

from sift_eval.checkers import CheckContext, run_builtin_check
from sift_eval.checkers.command import check_command
from sift_eval.checkers.output import check_output
from sift_eval.models import SCHEMA_VERSION, CheckSpec, RunRecord, TaskSpec


def _ctx(tmp_path: Path, output_text: str) -> CheckContext:
    run_dir = tmp_path / "run"
    ws = tmp_path / "ws"
    art = tmp_path / "art"
    run_dir.mkdir()
    ws.mkdir()
    art.mkdir()
    (run_dir / "output.txt").write_text(output_text, encoding="utf-8")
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
        duration_ms=10,
        status="ok",
        exit_code=0,
        timed_out=False,
        error=None,
        usage=None,
        workspace=None,
        task_snapshot={},
        config_snapshot={},
    )
    return CheckContext(
        run_dir=run_dir,
        run=run,
        task=TaskSpec(name="t", prompt="p"),
        grade_artifacts_dir=art,
        workspace=ws,
    )


def test_command_checker_exit_and_stdout(tmp_path: Path):
    ctx = _ctx(tmp_path, "")
    chk = CheckSpec(
        name="lint",
        type="command",
        layer="outcome",
        needs_workspace=True,
        config={
            "cmd": f"{sys.executable} -c \"print('AEL OK')\"",
            "expect_exit": 0,
            "stdout_contains": "AEL OK",
        },
    )
    res = check_command(chk, ctx)
    assert res.verdict == "pass"

    chk_fail = CheckSpec(
        name="lint_fail",
        type="command",
        layer="outcome",
        needs_workspace=True,
        config={"cmd": f"{sys.executable} -c \"import sys; sys.exit(2)\""},
    )
    assert check_command(chk_fail, ctx).verdict == "fail"


def test_output_checker_contains_regex_and_json_subset(tmp_path: Path):
    ctx = _ctx(tmp_path, '{"action": "refunded", "meta": {"id": 7, "ok": true}}')
    chk = CheckSpec(
        name="out",
        type="output",
        layer="outcome",
        config={
            "json_valid": True,
            "json_subset": {"action": "refunded", "meta": {"ok": True}},
            "not_contains": "ERROR",
        },
    )
    assert check_output(chk, ctx).verdict == "pass"

    chk_bad = CheckSpec(
        name="out_bad",
        type="output",
        layer="outcome",
        config={"json_subset": {"action": "denied"}},
    )
    assert check_output(chk_bad, ctx).verdict == "fail"


def test_run_builtin_check_dispatch_and_unknown(tmp_path: Path):
    ctx = _ctx(tmp_path, "hello world")
    res = run_builtin_check(
        CheckSpec(name="out", type="output", layer="outcome", config={"contains": "hello"}),
        ctx,
    )
    assert res.verdict == "pass"

    unknown = run_builtin_check(
        CheckSpec(name="bad", type="nonexistent", layer="outcome"),
        ctx,
    )
    assert unknown.verdict == "error"
    assert "Unknown checker type" in unknown.notes
