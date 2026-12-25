import dataclasses
import os
import sys
import time
from pathlib import Path

import pytest

from sift_eval.models import SCHEMA_VERSION, RunRecord, TraceRecorder
from sift_eval.proc import run_process, worker_pool


def test_run_record_roundtrip():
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
        timed_out=True,
        error="boom",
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
        warnings=["slow"],
        sift_version="9.9.9",
        agent={"program": "claude", "version": "2.0", "model": "m1"},
        batch_id="20261221T120000Z-b1",
        experiment="trim-prompt",
        env_kept_out=["GIT_DIR"],
        agent_env=["ANTHROPIC_MODEL"],
        trace_written_by="runner",
        trace_from={"sift_version": "0.1.3", "parser": "codex", "parser_revision": 1},
        suite_dir="/evals/demo",
    )
    # A field added to RunRecord later has to be given a value here, so it is round-tripped too.
    at_default = [
        f.name
        for f in dataclasses.fields(run)
        if (f.default is not dataclasses.MISSING and getattr(run, f.name) == f.default)
        or (f.default_factory is not dataclasses.MISSING and getattr(run, f.name) == f.default_factory())
    ]
    assert at_default == []
    restored = RunRecord.from_dict(run.to_dict())
    assert restored == run


def test_trace_recorder_events_and_usage_summary():
    rec = TraceRecorder()
    rec.message("user", "hello", turn=1)
    rec.tool_call("c1", "lookup", {"id": 1}, turn=1)
    rec.tool_result("c1", "lookup", {"ok": True}, is_error=False, ms=12, turn=1)
    rec.usage(model="m1", input_tokens=10, output_tokens=5, cost_usd=0.002)
    rec.usage(model="m1", input_tokens=20, output_tokens=7, cost_usd=0.003)

    assert rec.summary_usage() == {
        "input_tokens": 30,
        "output_tokens": 12,
        "cost_usd": 0.005,
    }


def test_timeout_kills_process_group(tmp_path: Path):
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


@pytest.mark.skipif(os.name == "nt", reason="process groups are POSIX")
def test_an_agent_that_ignores_sigterm_does_not_outlive_its_runner(tmp_path: Path):
    """The runner ends at once and leaves the agent, which then has nobody to wait for it."""
    agent = (
        "import pathlib, signal, time\n"
        "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
        "while True:\n"
        "    pathlib.Path('beat').write_text(str(time.monotonic()))\n"
        "    time.sleep(0.05)\n"
    )
    runner = (
        "import subprocess, sys, time\n"
        f"subprocess.Popen([sys.executable, '-c', {agent!r}])\n"
        "time.sleep(60)\n"
    )
    res = run_process(
        [sys.executable, "-c", runner], cwd=tmp_path, timeout_secs=1.0, grace_secs=0.3
    )
    assert res.timed_out is True
    time.sleep(0.2)
    last = (tmp_path / "beat").read_text()
    time.sleep(0.5)
    assert (tmp_path / "beat").read_text() == last


def test_a_program_can_print_what_the_systems_own_encoding_lacks(tmp_path: Path):
    # Windows gives a Python program that prints to a pipe cp1252, which has no check mark.
    res = run_process([sys.executable, "-c", "print('passed \\u2713')"], cwd=tmp_path)

    assert (res.exit_code, res.stdout.strip()) == (0, "passed \u2713"), res.stderr


@pytest.mark.skipif(os.name != "nt", reason="npm and its like are .cmd files on Windows only")
def test_a_command_on_path_can_be_a_cmd_file(tmp_path: Path):
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin" / "runtests.cmd").write_text("@echo started %1\n")
    env = dict(os.environ, PATH=f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}")

    res = run_process(["runtests", "unit"], cwd=tmp_path, env=env)

    assert res.stdout.strip() == "started unit"


def test_background_child_does_not_time_out(tmp_path: Path):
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


def test_a_command_that_ignores_the_request_to_end_is_killed(tmp_path: Path):
    script = (
        "import signal, time\n"
        # The request is SIGTERM, and Ctrl-Break on Windows.
        "signal.signal(getattr(signal, 'SIGBREAK', signal.SIGTERM), signal.SIG_IGN)\n"
        "print('started', flush=True)\n"
        "time.sleep(60)\n"
    )
    started = time.monotonic()
    res = run_process(
        [sys.executable, "-c", script],
        cwd=tmp_path,
        timeout_secs=1.0,
        grace_secs=0.2,
    )
    elapsed = time.monotonic() - started
    assert res.timed_out is True
    assert res.exit_code != 0
    assert "started" in res.stdout
    assert elapsed < 5.0


def test_ctrl_c_ends_the_commands_of_a_pool_and_starts_no_queued_one(tmp_path: Path):
    script = "import pathlib, sys, time; pathlib.Path(sys.argv[1]).touch(); time.sleep(60)"
    with pytest.raises(KeyboardInterrupt), worker_pool(2) as pool:
        for name in ("a", "b", "c", "d"):
            pool.submit(
                run_process, [sys.executable, "-c", script, name], cwd=tmp_path, timeout_secs=60
            )
        deadline = time.monotonic() + 20
        while len(list(tmp_path.iterdir())) < 2 and time.monotonic() < deadline:
            time.sleep(0.05)
        asked = time.monotonic()
        raise KeyboardInterrupt
    assert time.monotonic() - asked < 15
    assert sorted(path.name for path in tmp_path.iterdir()) == ["a", "b"]
