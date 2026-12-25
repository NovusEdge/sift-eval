"""The dollar limits of one trial and of one `sift run` call."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest
from small_eval import make_eval
from stand_ins import add_agent_program

from sift_eval.runner import RunSummary, run_suite

RUNNERS = Path(__file__).resolve().parent.parent / "snippets" / "runners"


def _start_runner(folder: Path, name: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(RUNNERS / name)],
        env=dict(
            os.environ,
            PATH=f"{folder / 'bin'}{os.pathsep}{os.environ['PATH']}",
            SIFT_PROMPT="hi",
            SIFT_MAX_COST_USD="1.0",
            OPENAI_API_KEY="k",
        ),
        capture_output=True,
        text=True,
        timeout=20,
    )


def _run_looping_opencode(folder: Path, step: dict[str, Any]) -> subprocess.CompletedProcess[str]:
    event = {"type": "step_finish", "part": {"type": "step-finish", **step}}
    add_agent_program(
        folder / "bin",
        "opencode",
        # A provider's rate limit on stderr must not turn the stop into a retry.
        "print('HTTP 429 too many requests', file=sys.stderr, flush=True)\n"
        "for _ in range(600):\n"
        f"    print({json.dumps(event)!r}, flush=True)\n"
        "    time.sleep(0.05)",
    )
    return _start_runner(folder, "run-opencode.py")


def test_an_opencode_trial_that_loops_is_stopped_at_its_cost_limit(tmp_path: Path) -> None:
    step = {"cost": 0.25, "tokens": {"input": 900, "output": 10}}
    stopped = _run_looping_opencode(tmp_path, step)

    assert stopped.returncode not in (0, 75)
    assert "cost limit of $1" in stopped.stderr
    # The step that reached the limit is in the output, or the trial would look cheaper.
    assert stopped.stdout.count("step_finish") >= 4


def test_an_opencode_trial_whose_model_has_no_price_does_not_go_on(tmp_path: Path) -> None:
    step = {"cost": 0, "tokens": {"input": 900, "output": 10}}
    stopped = _run_looping_opencode(tmp_path, step)

    assert stopped.returncode == 75
    assert "price" in stopped.stderr


@pytest.mark.parametrize("name", ["run-codex.py", "run-pi.py"])
def test_a_runner_that_cannot_keep_a_cost_limit_does_not_start_the_agent(
    tmp_path: Path, name: str
) -> None:
    started = tmp_path / "started"
    program = name.removeprefix("run-").removesuffix(".py")
    add_agent_program(tmp_path / "bin", program, f"pathlib.Path({str(started)!r}).touch()")

    refused = _start_runner(tmp_path, name)

    assert refused.returncode == 75
    assert "max_cost_usd" in refused.stderr
    assert not started.exists()


def _run_with_limit(
    folder: Path, *, trial_costs: float | None, limit: float, jobs: int
) -> tuple[RunSummary, int]:
    """Six trials wanted, of a config with max_cost_usd = 1. Also the most that ran at once."""
    root = make_eval(folder / "orders")
    running = folder / "running"
    running.mkdir()
    usage = {} if trial_costs is None else {"cost_usd": trial_costs}
    script = folder / "runner.py"
    script.write_text(
        "import os, pathlib, time\n"
        f"me = pathlib.Path({str(running)!r}) / str(os.getpid())\n"
        "me.touch()\n"
        "time.sleep(0.3)\n"
        "together = len([p for p in me.parent.iterdir() if p.suffix != '.seen'])\n"
        "me.with_suffix('.seen').write_text(str(together))\n"
        "me.unlink()\n"
        "run_dir = pathlib.Path(os.environ['SIFT_RUN_DIR'])\n"
        f"(run_dir / 'usage.json').write_text({json.dumps(usage)!r})\n",
        encoding="utf-8",
    )
    _write_config(root, script, 'trace_parser = "none"\n')
    summary = run_suite(root, n=6, jobs=jobs, max_cost_usd=limit)
    return summary, max(int(note.read_text()) for note in running.glob("*.seen"))


def _write_config(root: Path, script: Path, more: str = "") -> None:
    command = json.dumps(f'"{Path(sys.executable).as_posix()}" "{script.as_posix()}"')
    (root / "configs" / "default.toml").write_text(
        f'name = "default"\nrunner = {command}\nmax_cost_usd = 1.0\n{more}', encoding="utf-8"
    )


@pytest.mark.parametrize("jobs", [1, 4])
def test_a_run_starts_no_trial_that_could_pass_its_cost_limit(tmp_path: Path, jobs: int) -> None:
    summary, most_at_once = _run_with_limit(tmp_path, trial_costs=0.25, limit=1.5, jobs=jobs)

    # With $0.75 spent, a fourth trial could bring the call to $1.75.
    assert (summary.executed, summary.not_started) == (3, 3)
    # Two at once could cost $2, whatever they turn out to cost.
    assert most_at_once == 1
    assert any("3 trial(s) were not started" in warning for warning in summary.warnings)


def test_a_trial_that_reports_no_cost_counts_as_its_limit(tmp_path: Path) -> None:
    summary, _ = _run_with_limit(tmp_path, trial_costs=None, limit=2.0, jobs=4)

    assert (summary.executed, summary.not_started) == (2, 4)


def test_a_run_with_a_cost_limit_needs_one_in_every_config(tmp_path: Path) -> None:
    root = make_eval(tmp_path / "orders")

    with pytest.raises(ValueError, match=r"needs max_cost_usd in every config.*default"):
        run_suite(root, max_cost_usd=5.0)

    assert not (root / "runs").exists()


@pytest.mark.skipif(os.name == "nt", reason="Windows has no signal to send to one process")
def test_ctrl_c_ends_a_run_whose_next_trial_waits_for_the_cost_of_another(tmp_path: Path) -> None:
    root = make_eval(tmp_path / "orders")
    started = tmp_path / "started"
    started.mkdir()
    script = tmp_path / "runner.py"
    script.write_text(
        "import os, pathlib, time\n"
        f"(pathlib.Path({str(started)!r}) / str(os.getpid())).touch()\n"
        "time.sleep(60)\n",
        encoding="utf-8",
    )
    _write_config(root, script)
    command = [sys.executable, "-m", "sift_eval.cli", "run", str(root)]
    sift = subprocess.Popen(
        [*command, "-n", "3", "-j", "3", "--max-cost-usd", "1.5"],
        stderr=subprocess.DEVNULL,
        start_new_session=True,
        # A shell starts a background job with SIGINT ignored, and sift leaves it so.
        preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL),
    )
    try:
        deadline = time.monotonic() + 20
        while not list(started.iterdir()):
            assert time.monotonic() < deadline
            time.sleep(0.05)
        sift.send_signal(signal.SIGINT)
        assert sift.wait(timeout=20) == -signal.SIGINT
        assert len(list(started.iterdir())) == 1
    finally:
        sift.kill()
        sift.wait()
