"""`sift run` and `sift grade` stopped half way: nothing goes on, and nothing false is saved."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
from small_eval import make_eval, save_trial

pytestmark = pytest.mark.skipif(
    os.name == "nt", reason="Windows has no signal to send to one process"
)

# Starts a child, as a runner starts its agent, and notes both process ids in one step.
RUNNER = """
import os, pathlib, signal, subprocess, sys, time
if {ignores_sigterm}:
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
note = pathlib.Path({notes!r}) / str(os.getpid())
note.with_suffix(".part").write_text(f"{{os.getpid()}} {{child.pid}}")
note.with_suffix(".part").rename(note)
time.sleep(60)
"""


def _slow_command(folder: Path, *, ignores_sigterm: bool = False) -> tuple[str, Path]:
    notes = folder / "notes"
    notes.mkdir()
    script = folder / "slow.py"
    script.write_text(
        RUNNER.format(notes=str(notes), ignores_sigterm=ignores_sigterm), encoding="utf-8"
    )
    return f"{sys.executable} {script}", notes


def _wait_until(is_true: Callable[[], bool], what: str, secs: float = 20.0) -> None:
    deadline = time.monotonic() + secs
    while not is_true():
        assert time.monotonic() < deadline, f"after {secs}s still not: {what}"
        time.sleep(0.05)


def _started(notes: Path) -> list[Path]:
    return [path for path in notes.iterdir() if path.suffix != ".part"]


def _is_alive(pid: int) -> bool:
    # A process that ended and was not waited for still answers to signal 0.
    done = subprocess.run(
        ["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True, check=False
    )
    state = done.stdout.strip()
    return bool(state) and not state.startswith("Z")


def _alive(notes: Path) -> list[int]:
    pids = [int(pid) for note in _started(notes) for pid in note.read_text().split()]
    return [pid for pid in pids if _is_alive(pid)]


@contextmanager
def _sift(*args: str, notes: Path) -> Iterator[subprocess.Popen[str]]:
    # Its own session, so that a signal reaches sift alone and not its commands.
    proc = subprocess.Popen(
        [sys.executable, "-m", "sift_eval.cli", *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
        # A shell starts a background job with SIGINT ignored, the job passes that on, and
        # sift leaves an ignored signal ignored.
        preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL),
    )
    try:
        yield proc
    finally:
        proc.kill()
        proc.communicate()
        for pid in _alive(notes):
            os.kill(pid, signal.SIGKILL)


@pytest.mark.parametrize("jobs", [1, 2])
# By name: Windows has no SIGHUP, and also reads this line of a test it skips.
@pytest.mark.parametrize("name", ["SIGINT", "SIGTERM", "SIGHUP"])
def test_a_stopped_run_ends_its_agents_and_starts_no_other_trial(
    tmp_path: Path, name: str, jobs: int
) -> None:
    sig = signal.Signals[name]
    root = make_eval(tmp_path / "orders")
    command, notes = _slow_command(tmp_path)
    (root / "configs" / "default.toml").write_text(
        f'name = "default"\nrunner = {json.dumps(command)}\n', encoding="utf-8"
    )
    with _sift("run", str(root), "-n", "4", "-j", str(jobs), notes=notes) as sift:
        _wait_until(lambda: len(_started(notes)) == jobs, f"{jobs} agents running")
        sift.send_signal(sig)
        _, stderr = sift.communicate(timeout=20)

        assert _alive(notes) == []
        assert len(_started(notes)) == jobs
        # Ended by the signal, so that a shell script or a supervisor sees what happened.
        assert sift.returncode == -sig
        assert stderr == f"sift run: stopped by {name}\n"

    runs = root / "runs" / "orders"
    # A trial that was stopped is no failure of the agent, and the next run makes it up.
    assert list(runs.rglob("run.json")) == []
    [record] = runs.glob("*.batch.json")
    assert json.loads(record.read_text(encoding="utf-8"))["run"]["end"] == "interrupted"


def test_a_second_signal_does_not_wait_for_an_agent_that_ignores_the_first(tmp_path: Path) -> None:
    root = make_eval(tmp_path / "orders")
    command, notes = _slow_command(tmp_path, ignores_sigterm=True)
    (root / "configs" / "default.toml").write_text(
        f'name = "default"\nrunner = {json.dumps(command)}\n', encoding="utf-8"
    )
    with _sift("run", str(root), "-n", "2", "-j", "2", notes=notes) as sift:
        _wait_until(lambda: len(_started(notes)) == 2, "2 agents running")
        sift.send_signal(signal.SIGINT)
        time.sleep(1.5)
        assert sift.poll() is None, "the agents get time to end by themselves"
        asked_again = time.monotonic()
        sift.send_signal(signal.SIGINT)
        sift.communicate(timeout=20)

        assert time.monotonic() - asked_again < 2.0
        assert sift.returncode == -signal.SIGINT
        _wait_until(lambda: _alive(notes) == [], "the agents ended")


def test_a_stopped_grading_ends_its_checks_and_grades_no_other_trial(tmp_path: Path) -> None:
    command, notes = _slow_command(tmp_path)
    grader = (
        'name = "default"\n\n[[checks]]\nname = "slow"\ntype = "command"\n'
        f"cmd = {json.dumps(command)}\nneeds_workspace = false\n"
    )
    root = make_eval(tmp_path / "orders", grader=grader)
    trials = [save_trial(root, f"20261225T10000{i}Z-aaa11{i}") for i in range(4)]
    with _sift("grade", str(root), "-j", "2", notes=notes) as sift:
        _wait_until(lambda: len(_started(notes)) == 2, "2 checks running")
        sift.send_signal(signal.SIGTERM)
        sift.communicate(timeout=20)

        assert _alive(notes) == []
        assert len(_started(notes)) == 2
    assert [trial for trial in trials if list(trial.rglob("grade.json"))] == []
