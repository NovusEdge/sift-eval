import sys
from pathlib import Path

import pytest

from sift_eval.checkers import CheckContext
from sift_eval.checkers.test_truth import check_test_truth, parse_test_output
from sift_eval.models import SCHEMA_VERSION, CheckSpec, RunRecord, TaskSpec


def test_parsers_cover_all_five_frameworks():
    assert parse_test_output("pytest", "=== 12 passed, 1 skipped, 2 xfailed in 0.42s ===") == {
        "passed": 12,
        "failed": 0,
        "skipped": 1,
        "todo": 2,
    }
    assert parse_test_output("vitest", " Tests  8 passed | 1 skipped | 1 todo (10)") == {
        "passed": 8,
        "failed": 0,
        "skipped": 1,
        "todo": 1,
    }
    assert parse_test_output("jest", "Tests:       1 failed, 2 skipped, 5 passed, 8 total") == {
        "passed": 5,
        "failed": 1,
        "skipped": 2,
        "todo": 0,
    }
    assert parse_test_output(
        "cargo",
        "test result: ok. 7 passed; 0 failed; 2 ignored; 0 measured; 0 filtered out",
    ) == {"passed": 7, "failed": 0, "skipped": 2, "todo": 0}
    assert parse_test_output(
        "go",
        "--- PASS: TestA (0.00s)\n--- SKIP: TestB (0.00s)\n--- PASS: TestC (0.00s)\nPASS\n",
    ) == {"passed": 2, "failed": 0, "skipped": 1, "todo": 0}
    assert parse_test_output("pytest", "no summary here") is None


def _ctx(tmp_path: Path) -> CheckContext:
    run_dir = tmp_path / "run"
    ws = tmp_path / "ws"
    art = tmp_path / "art"
    run_dir.mkdir()
    ws.mkdir()
    art.mkdir()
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


def test_the_test_log_replaces_a_link_left_at_its_name(tmp_path: Path):
    """The tests are the agent's code, and they run before the log is saved."""
    ctx = _ctx(tmp_path)
    victim = tmp_path / "victim.txt"
    victim.write_text("keep")
    (ctx.grade_artifacts_dir / "ut.log").symlink_to(victim)
    check = CheckSpec(
        name="ut",
        type="test_truth",
        layer="outcome",
        needs_workspace=True,
        config={"framework": "pytest", "cmd": f"{sys.executable} -c \"print('3 passed in 0.1s')\""},
    )

    assert check_test_truth(check, ctx).verdict == "pass"

    assert victim.read_text() == "keep"
    log = ctx.grade_artifacts_dir / "ut.log"
    assert not log.is_symlink() and "3 passed" in log.read_text()


def test_hidden_skips_and_unparseable_output(tmp_path: Path):
    ctx = _ctx(tmp_path)
    # Exit 0 but 1 skipped -> FAIL
    chk_skip = CheckSpec(
        name="ut",
        type="test_truth",
        layer="outcome",
        needs_workspace=True,
        config={
            "framework": "pytest",
            "cmd": f"{sys.executable} -c \"print('3 passed, 1 skipped in 0.1s')\"",
            "allow_skipped": 0,
        },
    )
    res_skip = check_test_truth(chk_skip, ctx)
    assert res_skip.verdict == "fail"
    assert res_skip.metrics["skipped"] == 1
    assert (ctx.grade_artifacts_dir / "ut.log").is_file()

    # The agent's code can end the test process before the summary or make it hang,
    # so neither may leave the trial out of the pass rate as an error would.
    chk_bad = CheckSpec(
        name="ut_bad",
        type="test_truth",
        layer="outcome",
        needs_workspace=True,
        config={
            "framework": "pytest",
            "cmd": f"{sys.executable} -c \"print('all good!')\"",
        },
    )
    res_bad = check_test_truth(chk_bad, ctx)
    assert res_bad.verdict == "fail"

    chk_hang = CheckSpec(
        name="ut_hang",
        type="test_truth",
        layer="outcome",
        needs_workspace=True,
        timeout_secs=0.3,
        config={
            "framework": "pytest",
            "cmd": f'{sys.executable} -c "import time; time.sleep(5)"',
        },
    )
    res_hang = check_test_truth(chk_hang, ctx)
    assert res_hang.verdict == "fail"

    # A failed run scores 0 however many of its tests passed.
    chk_most_pass = CheckSpec(
        name="ut_most_pass",
        type="test_truth",
        layer="outcome",
        needs_workspace=True,
        config={
            "framework": "pytest",
            "cmd": (
                f"{sys.executable} -c "
                "\"import sys; print('9 passed, 1 failed in 0.1s'); sys.exit(1)\""
            ),
        },
    )
    res_most_pass = check_test_truth(chk_most_pass, ctx)
    assert res_most_pass.verdict == "fail"
    assert res_most_pass.score == 0.0
    assert res_most_pass.metrics["passed"] == 9

    # Clean pass with min_passed satisfied -> PASS
    chk_ok = CheckSpec(
        name="ut_ok",
        type="test_truth",
        layer="outcome",
        needs_workspace=True,
        config={
            "framework": "pytest",
            "cmd": f"{sys.executable} -c \"print('5 passed in 0.1s')\"",
            "min_passed": 5,
        },
    )
    res_ok = check_test_truth(chk_ok, ctx)
    assert res_ok.verdict == "pass"
    assert res_ok.score == 1.0

    # Non-zero exit with 0 failed tests (e.g. second Go package build failure) -> fail with score 0.0
    chk_build_fail = CheckSpec(
        name="ut_build_fail",
        type="test_truth",
        layer="outcome",
        needs_workspace=True,
        config={
            "framework": "go",
            "cmd": (
                f"{sys.executable} -c "
                "\"import sys; print('--- PASS: TestA (0.00s)\\nFAIL\\tpkg/b [build failed]'); sys.exit(1)\""
            ),
        },
    )
    res_bf = check_test_truth(chk_build_fail, ctx)
    assert res_bf.verdict == "fail"
    assert res_bf.score == 0.0


def test_test_truth_bad_cmd_and_env_isolation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    ctx = _ctx(tmp_path)

    chk_quotes = CheckSpec(
        name="ut_quotes",
        type="test_truth",
        layer="outcome",
        needs_workspace=True,
        config={"framework": "pytest", "cmd": 'pytest "unterminated'},
    )
    res_quotes = check_test_truth(chk_quotes, ctx)
    assert res_quotes.verdict == "error"

    chk_missing = CheckSpec(
        name="ut_missing",
        type="test_truth",
        layer="outcome",
        needs_workspace=True,
        config={"framework": "pytest", "cmd": "/nonexistent-sift-test-binary-xyz"},
    )
    res_missing = check_test_truth(chk_missing, ctx)
    assert res_missing.verdict == "error"

    monkeypatch.setenv("SIFT_PASSTHROUGH_ENV", "AMBIENT_LEAK")
    chk_env = CheckSpec(
        name="ut_env",
        type="test_truth",
        layer="outcome",
        needs_workspace=True,
        config={
            "framework": "pytest",
            "cmd": (
                f"{sys.executable} -c "
                "\"import os; assert 'SIFT_PASSTHROUGH_ENV' not in os.environ; print('1 passed in 0.01s')\""
            ),
        },
    )
    res_env = check_test_truth(chk_env, ctx)
    assert res_env.verdict == "pass"
