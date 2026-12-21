from __future__ import annotations

import os
import signal
import subprocess
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ProcResult:
    exit_code: int
    stdout: str
    stderr: str
    timed_out: bool
    duration_ms: int


def build_sandbox_argv(
    sandbox: Path,
    *,
    mode: str,
    workspace: Path,
    run_dir: Path,
    cmd: Sequence[str],
) -> list[str]:
    return [
        str(sandbox),
        "--mode",
        mode,
        "--workspace",
        str(workspace),
        "--run-dir",
        str(run_dir),
        "--",
        *cmd,
    ]


def _kill_process_group(pid: int, sig: int) -> None:
    try:
        os.killpg(pid, sig)
    except ProcessLookupError:
        pass
    except PermissionError:
        try:
            os.kill(pid, sig)
        except ProcessLookupError:
            pass


def run_process(
    argv: Sequence[str],
    *,
    cwd: Path,
    env: Mapping[str, str] | None = None,
    timeout_secs: float = 300.0,
    stdin_text: str | None = None,
    grace_secs: float = 5.0,
) -> ProcResult:
    """Run argv in a new session; on timeout send SIGTERM -> grace -> SIGKILL to process group."""
    started = time.monotonic()
    proc = subprocess.Popen(
        list(argv),
        cwd=str(cwd),
        env=dict(env) if env is not None else None,
        stdin=subprocess.PIPE if stdin_text is not None else subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        start_new_session=True,
    )
    timed_out = False
    try:
        stdout, stderr = proc.communicate(input=stdin_text, timeout=timeout_secs)
    except subprocess.TimeoutExpired:
        timed_out = True
        _kill_process_group(proc.pid, signal.SIGTERM)
        try:
            stdout, stderr = proc.communicate(timeout=grace_secs)
        except subprocess.TimeoutExpired:
            _kill_process_group(proc.pid, signal.SIGKILL)
            stdout, stderr = proc.communicate()

    duration_ms = int((time.monotonic() - started) * 1000)
    exit_code = proc.returncode if proc.returncode is not None else -1
    return ProcResult(
        exit_code=exit_code,
        stdout=stdout or "",
        stderr=stderr or "",
        timed_out=timed_out,
        duration_ms=duration_ms,
    )
