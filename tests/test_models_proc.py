import os
import sys
import time
from pathlib import Path

from sift_eval.models import (
    EX_TEMPFAIL,
    SCHEMA_VERSION,
    CheckResult,
    GradeRecord,
    InfraError,
    RunRecord,
    TraceRecorder,
)
from sift_eval.proc import build_sandbox_argv, run_process


def test_run_and_grade_record_roundtrip():
    run = RunRecord(
        schema_version=SCHEMA_VERSION,
        suite="demo",
        task="t1",
        config="default",
        config_slug="default",
        model="m1",
        trial_id="20261221T120000Z-abcdef",
        started_at="2026-12-21T12:00:00Z",
        finished_at="2026-12-21T12:00:05Z",
        duration_ms=5000,
        status="ok",
        exit_code=0,
        timed_out=False,
        error=None,
        usage={"input_tokens": 100, "output_tokens": 50, "cost_usd": 0.01},
        workspace={
            "source": "../fx",
            "baseline_tree_sha": "abc123",
            "changed_files": {"added": [], "modified": ["a.py"], "deleted": []},
            "has_diff": True,
            "diff_truncated": False,
        },
        task_snapshot={"name": "t1"},
        config_snapshot={"name": "default"},
        warnings=[],
    )
    restored = RunRecord.from_dict(run.to_dict())
    assert restored == run

    check = CheckResult(
        name="tests",
        type="test_truth",
        layer="outcome",
        verdict="pass",
        score=1.0,
        metrics={"passed": 4, "skipped": 0},
        notes="4 passed",
        details={"raw": "ok"},
    )
    grade = GradeRecord(
        schema_version=SCHEMA_VERSION,
        grader="default",
        grader_hash="deadbeef",
        hash_inputs={"version": "0.1.0"},
        verdict="pass",
        graded_at="2026-12-21T12:00:06Z",
        run_status="ok",
        checks=[check],
        checker_errors=[],
    )
    assert GradeRecord.from_dict(grade.to_dict()) == grade
    assert EX_TEMPFAIL == 75
    assert issubclass(InfraError, Exception)


def test_trace_recorder_events_and_usage_summary():
    rec = TraceRecorder()
    rec.message("user", "hello", turn=1)
    rec.tool_call("c1", "lookup", {"id": 1}, turn=1)
    rec.tool_result("c1", "lookup", {"ok": True}, is_error=False, ms=12, turn=1)
    rec.usage(model="m1", input_tokens=10, output_tokens=5, cost_usd=0.002)
    rec.usage(model="m1", input_tokens=20, output_tokens=7, cost_usd=0.003)

    assert len(rec.events) == 5
    assert rec.events[1]["type"] == "tool_call"
    assert rec.summary_usage() == {
        "input_tokens": 30,
        "output_tokens": 12,
        "cost_usd": 0.005,
    }


def test_run_process_kills_entire_process_group_on_timeout(tmp_path: Path):
    pid_file = tmp_path / "child.pid"
    script = (
        "import pathlib, subprocess, sys, time\n"
        f"p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
        f"pathlib.Path({str(pid_file)!r}).write_text(str(p.pid))\n"
        "time.sleep(60)\n"
    )
    res = run_process(
        [sys.executable, "-c", script],
        cwd=tmp_path,
        timeout_secs=0.4,
        grace_secs=0.2,
    )
    assert res.timed_out is True
    assert res.exit_code != 0
    child_pid = int(pid_file.read_text().strip())
    # Give kernel a brief moment to reap the killed child process
    deadline = time.monotonic() + 1.0
    alive = True
    while time.monotonic() < deadline:
        try:
            os.kill(child_pid, 0)
        except ProcessLookupError:
            alive = False
            break
        time.sleep(0.05)
    assert alive is False


def test_build_sandbox_argv():
    argv = build_sandbox_argv(
        Path("/tmp/docker.sh"),
        mode="checker",
        workspace=Path("/tmp/ws"),
        run_dir=Path("/tmp/run"),
        cmd=["pytest", "-q"],
    )
    assert argv == [
        "/tmp/docker.sh",
        "--mode",
        "checker",
        "--workspace",
        "/tmp/ws",
        "--run-dir",
        "/tmp/run",
        "--",
        "pytest",
        "-q",
    ]


def test_run_process_background_child_holding_fds_does_not_timeout(tmp_path: Path):
    res = run_process(
        ["sh", "-c", "sleep 30 & echo done"],
        cwd=tmp_path,
        timeout_secs=3,
        grace_secs=1,
    )
    assert res.exit_code == 0
    assert res.timed_out is False
    assert res.stdout.strip() == "done"
    assert res.duration_ms < 2000


def test_run_process_sigterm_ignoring_child_escalates_to_sigkill(tmp_path: Path):
    script = (
        "import signal, time\n"
        "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
        "print('started', flush=True)\n"
        "time.sleep(60)\n"
    )
    started = time.monotonic()
    res = run_process(
        [sys.executable, "-c", script],
        cwd=tmp_path,
        timeout_secs=0.3,
        grace_secs=0.2,
    )
    elapsed = time.monotonic() - started
    assert res.timed_out is True
    assert res.exit_code != 0
    assert "started" in res.stdout
    assert elapsed < 3.0


def test_run_process_stdin_text_file_backed(tmp_path: Path):
    res = run_process(
        [sys.executable, "-c", "import sys; print(sys.stdin.read().upper(), end='')"],
        cwd=tmp_path,
        stdin_text="hello world",
        timeout_secs=5,
    )
    assert res.exit_code == 0
    assert res.timed_out is False
    assert res.stdout == "HELLO WORLD"
