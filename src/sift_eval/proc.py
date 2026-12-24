from __future__ import annotations

import os
import signal
import subprocess
import sys
import tempfile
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


def _kill_process_group(proc: subprocess.Popen[bytes], sig: int) -> None:
    if os.name == "nt":
        _kill_windows_tree(proc, graceful=sig == signal.SIGTERM)
        return
    try:
        os.killpg(proc.pid, sig)
    except ProcessLookupError:
        pass
    except PermissionError:
        try:
            os.kill(proc.pid, sig)
        except ProcessLookupError:
            pass


def _kill_windows_tree(proc: subprocess.Popen[bytes], *, graceful: bool) -> None:
    # TerminateProcess (proc.terminate/kill) ends only the direct child, which would
    # orphan the node process behind an npm .cmd shim and skip docker.py's cleanup.
    # CTRL_BREAK_EVENT reaches the whole group made by CREATE_NEW_PROCESS_GROUP and
    # lets wrappers clean up; taskkill /T is the hard stop for the whole tree.
    if graceful:
        try:
            proc.send_signal(signal.CTRL_BREAK_EVENT)
        except OSError:
            pass
        return
    subprocess.run(
        ["taskkill", "/T", "/F", "/PID", str(proc.pid)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )


def _normalize_argv(argv: Sequence[str]) -> list[str]:
    cmd = list(argv)
    if os.name == "nt" and cmd and cmd[0].lower().endswith(".py"):
        return [sys.executable, *cmd]
    return cmd


def run_process(
    argv: Sequence[str],
    *,
    cwd: Path,
    env: Mapping[str, str] | None = None,
    timeout_secs: float = 300.0,
    grace_secs: float = 5.0,
) -> ProcResult:
    """Run argv in a new session; on timeout send SIGTERM -> grace -> SIGKILL to process group."""
    started = time.monotonic()
    stdout_f = tempfile.TemporaryFile(mode="w+b")
    stderr_f = tempfile.TemporaryFile(mode="w+b")
    try:
        popen_kwargs: dict[str, object] = {}
        if os.name == "posix":
            popen_kwargs["start_new_session"] = True
        else:
            popen_kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP

        # A child started with `cwd` still has the caller's PWD, and some programs take
        # their working folder from it: opencode worked in the folder sift was started
        # from, read the hidden tests there and edited the repository under test.
        child_env = dict(os.environ if env is None else env)
        child_env["PWD"] = os.path.abspath(cwd)
        child_env.pop("OLDPWD", None)
        proc = subprocess.Popen(
            _normalize_argv(argv),
            cwd=str(cwd),
            env=child_env,
            stdin=subprocess.DEVNULL,
            stdout=stdout_f,
            stderr=stderr_f,
            **popen_kwargs,  # type: ignore[arg-type]
        )
        timed_out = False
        try:
            proc.wait(timeout=timeout_secs)
        except subprocess.TimeoutExpired:
            timed_out = True
            _kill_process_group(proc, signal.SIGTERM)
            try:
                proc.wait(timeout=grace_secs)
            except subprocess.TimeoutExpired:
                _kill_process_group(proc, getattr(signal, "SIGKILL", signal.SIGTERM))
                try:
                    proc.wait(timeout=5.0)
                except subprocess.TimeoutExpired:
                    pass
        else:
            if os.name == "posix":
                _kill_process_group(proc, signal.SIGTERM)

        stdout_f.seek(0)
        stderr_f.seek(0)
        stdout = stdout_f.read().decode("utf-8", errors="replace")
        stderr = stderr_f.read().decode("utf-8", errors="replace")
    finally:
        stdout_f.close()
        stderr_f.close()

    duration_ms = int((time.monotonic() - started) * 1000)
    exit_code = proc.returncode if proc.returncode is not None else -1
    return ProcResult(
        exit_code=exit_code,
        stdout=stdout,
        stderr=stderr,
        timed_out=timed_out,
        duration_ms=duration_ms,
    )
