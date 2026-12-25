import sys
from pathlib import Path

import pytest

import sift_eval.checkers as checkers
from sift_eval.checkers import CheckContext, register_checker, run_builtin_check
from sift_eval.checkers.command import check_command
from sift_eval.checkers.output import check_output
from sift_eval.models import SCHEMA_VERSION, CheckResult, CheckSpec, RunRecord, TaskSpec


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

    script = "import sys; print('AEL OK'); print('Traceback', file=sys.stderr)"
    for option in (
        {"stdout_contains": "all green"},
        {"stdout_regex": r"^\d+ passed"},
        {"stderr_not_contains": "Traceback"},
    ):
        chk_text = CheckSpec(
            name="lint_text",
            type="command",
            layer="outcome",
            needs_workspace=True,
            config={"cmd": f'{sys.executable} -c "{script}"', **option},
        )
        assert check_command(chk_text, ctx).verdict == "fail", option


@pytest.mark.parametrize(
    ("script", "said"),
    [
        ("print('2 files'); print('app.py copies the price rule'); print()", "app.py copies"),
        ("print('no such file', file=sys.stderr)", "no such file"),
    ],
)
def test_a_failed_commands_note_has_the_last_line_it_printed(
    tmp_path: Path, script: str, said: str
) -> None:
    check = CheckSpec(
        name="rule",
        type="command",
        layer="outcome",
        needs_workspace=True,
        config={"cmd": f'{sys.executable} -c "import sys; {script}; sys.exit(1)"'},
    )
    assert said in check_command(check, _ctx(tmp_path, "")).notes


def test_output_checker_not_contains_regex_and_json_subset(tmp_path: Path):
    ctx = _ctx(tmp_path, '{"action": "refunded", "meta": {"id": 7, "ok": true}}')
    chk = CheckSpec(
        name="out",
        type="output",
        layer="outcome",
        config={
            "json_valid": True,
            "json_subset": {"action": "refunded", "meta": {"ok": True}},
            "not_contains": "ERROR",
            "regex": r'"id": \d+',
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

    chk_no_match = CheckSpec(
        name="out_no_match",
        type="output",
        layer="outcome",
        config={"regex": r'"id": "[a-z]+"'},
    )
    assert check_output(chk_no_match, ctx).verdict == "fail"


def test_an_unknown_checker_type_is_an_error(tmp_path: Path):
    ctx = _ctx(tmp_path, "hello world")
    unknown = run_builtin_check(
        CheckSpec(name="bad", type="nonexistent", layer="outcome"),
        ctx,
    )
    assert unknown.verdict == "error"


def test_custom_checker_survives_builtin_loading(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(checkers, "_REGISTRY", {})
    monkeypatch.setattr(checkers, "_LOADED", False)

    def _custom_checker(check: CheckSpec, _ctx: CheckContext) -> CheckResult:
        return CheckResult(
            name=check.name,
            type=check.type,
            layer=check.layer,
            verdict="pass",
            score=1.0,
            notes="custom-ran",
        )

    register_checker("custom_type", _custom_checker)
    register_checker("diff_guard", _custom_checker)

    ctx = _ctx(tmp_path, "hello world")
    builtin_res = run_builtin_check(
        CheckSpec(name="out", type="output", layer="outcome", config={"contains": "hello"}),
        ctx,
    )
    assert builtin_res.verdict == "pass"

    custom_res = run_builtin_check(
        CheckSpec(name="cust", type="custom_type", layer="outcome"),
        ctx,
    )
    assert custom_res.verdict == "pass"
    assert custom_res.notes == "custom-ran"

    override_res = run_builtin_check(
        CheckSpec(name="dg", type="diff_guard", layer="behavior"),
        ctx,
    )
    assert override_res.verdict == "pass"
    assert override_res.notes == "custom-ran"


def test_output_checker_json_null_fails_json_subset(tmp_path: Path):
    ctx = _ctx(tmp_path, "null")
    chk = CheckSpec(
        name="out_null",
        type="output",
        layer="outcome",
        config={"json_subset": {"action": "refunded"}},
    )
    res = check_output(chk, ctx)
    assert res.verdict == "fail"


def test_command_bad_cmd_and_env_isolation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    ctx = _ctx(tmp_path, "")

    chk_quotes = CheckSpec(
        name="cmd_quotes",
        type="command",
        layer="outcome",
        needs_workspace=True,
        config={"cmd": 'echo "unterminated'},
    )
    assert check_command(chk_quotes, ctx).verdict == "error"

    chk_missing = CheckSpec(
        name="cmd_missing",
        type="command",
        layer="outcome",
        needs_workspace=True,
        config={"cmd": "/nonexistent-sift-cmd-binary-xyz"},
    )
    assert check_command(chk_missing, ctx).verdict == "error"

    monkeypatch.setenv("SIFT_WORKSPACE", "/ambient/leaked/workspace")
    monkeypatch.setenv("SIFT_PASSTHROUGH_ENV", "AMBIENT_LEAK")
    ctx_no_ws = CheckContext(
        run_dir=ctx.run_dir,
        run=ctx.run,
        task=ctx.task,
        grade_artifacts_dir=ctx.grade_artifacts_dir,
        workspace=None,
    )
    chk_env = CheckSpec(
        name="cmd_env",
        type="command",
        layer="outcome",
        needs_workspace=False,
        config={
            "cmd": (
                f"{sys.executable} -c "
                "\"import os; assert 'SIFT_WORKSPACE' not in os.environ; "
                "assert 'SIFT_PASSTHROUGH_ENV' not in os.environ; print('ok')\""
            ),
        },
    )
    assert check_command(chk_env, ctx_no_ws).verdict == "pass"
