from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Iterable, Iterator, Mapping, Sequence
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import NoReturn, TypeVar

from sift_eval.cross_os import IS_WINDOWS, is_given_as_path

_T = TypeVar("_T")

# On Windows, Ctrl-C does not end a wait that has no time limit, so every wait has one.
_LOOK_UP_SECS = 0.25
# `uv run` passes on a signal that the terminal or a supervisor also sent to sift itself.
_SAME_REQUEST_SECS = 1.0

_running: set[subprocess.Popen[bytes]] = set()
_worker = threading.local()


class Stopped(KeyboardInterrupt):
    """A signal asked sift to stop. Handled wherever Ctrl-C is."""

    def __init__(self, signum: int) -> None:
        super().__init__(signum)
        self.signum = signum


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


def _kill_process_group(proc: subprocess.Popen[bytes], *, force: bool = False) -> None:
    """Ask the group to end, or with `force` end it without asking."""
    if os.name == "nt":
        _kill_windows_tree(proc, graceful=not force)
        return
    sig = signal.SIGKILL if force else signal.SIGTERM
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


def _group_is_running(proc: subprocess.Popen[bytes]) -> bool:
    if proc.poll() is None:
        return True
    if os.name != "posix":
        return False
    try:
        os.killpg(proc.pid, 0)
    # macOS answers PermissionError for a group with only ended processes left in it.
    except (ProcessLookupError, PermissionError):
        return False
    return True


def _end_process(proc: subprocess.Popen[bytes], grace_secs: float) -> None:
    """SIGTERM, then SIGKILL for what is left of the process group after the grace time.

    The group and not only `proc`: a runner that ends at once can leave an agent behind
    that takes no notice of SIGTERM.
    """
    deadline = time.monotonic() + grace_secs
    _kill_process_group(proc)
    try:
        proc.wait(timeout=grace_secs)
    except subprocess.TimeoutExpired:
        pass
    while _group_is_running(proc) and time.monotonic() < deadline:
        time.sleep(0.05)
    if _group_is_running(proc):
        _kill_process_group(proc, force=True)
        try:
            proc.wait(timeout=5.0)
        except subprocess.TimeoutExpired:
            pass


def _wait(proc: subprocess.Popen[bytes], timeout_secs: float) -> None:
    deadline = time.monotonic() + timeout_secs
    while True:
        check_not_stopped()
        left = deadline - time.monotonic()
        try:
            proc.wait(timeout=max(0.0, min(left, _LOOK_UP_SECS)))
        except subprocess.TimeoutExpired:
            if left <= _LOOK_UP_SECS:
                raise
        else:
            return


def check_not_stopped() -> None:
    """Raise KeyboardInterrupt in a `worker_pool` call once Ctrl-C stopped the pool."""
    stop: threading.Event | None = getattr(_worker, "stop", None)
    if stop is not None and stop.is_set():
        raise KeyboardInterrupt


@contextmanager
def worker_pool(jobs: int) -> Iterator[ThreadPoolExecutor]:
    """A thread pool that Ctrl-C stops: no queued call starts, and `run_process` in a
    call that is running ends its process and raises KeyboardInterrupt there.

    Python raises KeyboardInterrupt in the main thread only. A plain pool then waits
    for every queued call to run. Any other exception still does that here.
    """
    stop = threading.Event()

    def join_pool() -> None:
        _worker.stop = stop

    with ThreadPoolExecutor(max_workers=jobs, initializer=join_pool) as pool:
        try:
            yield pool
        except KeyboardInterrupt:
            stop.set()
            pool.shutdown(cancel_futures=True)
            raise


def as_they_end(futures: Iterable[Future[_T]]) -> Iterator[Future[_T]]:
    """`as_completed`, except that Ctrl-C ends the wait on Windows too."""
    pending = set(futures)
    while pending:
        done, pending = wait(pending, timeout=_LOOK_UP_SECS, return_when=FIRST_COMPLETED)
        yield from done


@contextmanager
def stopped_by_signals() -> Iterator[None]:
    """Raise `Stopped` for the first signal that asks sift to end.

    A command runs in a session of its own, so neither the terminal nor whoever ends sift
    reaches it. Without this, an agent goes on working, and costing, after sift is gone.
    A second signal kills the commands at once and ends sift.
    """
    if threading.current_thread() is not threading.main_thread():
        yield
        return
    asked_at: float | None = None

    def on_signal(signum: int, _frame: object) -> None:
        nonlocal asked_at
        if asked_at is None:
            asked_at = time.monotonic()
            raise Stopped(signum)
        if time.monotonic() - asked_at < _SAME_REQUEST_SECS:
            return
        for proc in list(_running):
            _kill_process_group(proc, force=True)
        end_by_signal(signum)

    before = {}
    for name in ("SIGINT", "SIGTERM", "SIGHUP", "SIGBREAK"):
        sig = getattr(signal, name, None)
        # Ignored by whoever started sift, as `nohup` does with SIGHUP: it stays so.
        if sig is not None and signal.getsignal(sig) != signal.SIG_IGN:
            before[sig] = signal.signal(sig, on_signal)
    try:
        yield
    finally:
        for sig, handler in before.items():
            signal.signal(sig, handler if handler is not None else signal.SIG_DFL)


def end_running(grace_secs: float = 5.0) -> None:
    """End every command that a `run_process` call of this process still waits for."""
    for proc in list(_running):
        _end_process(proc, grace_secs)


def end_by_signal(signum: int) -> NoReturn:
    """End as the signal itself would have. A shell stops its script only for a command
    that Ctrl-C ended, and not for one that exited with 130."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.flush()
        except (OSError, ValueError):
            pass
    if os.name == "posix":
        signal.signal(signum, signal.SIG_DFL)
        os.kill(os.getpid(), signum)
    os._exit(128 + signum)


def _as_windows_starts_it(argv: Sequence[str], env: Mapping[str, str]) -> list[str]:
    program, *arguments = argv
    if not is_given_as_path(program):
        # npm, npx and most agent CLIs are .cmd files, and for a bare name Windows itself
        # looks for an .exe only.
        program = shutil.which(program, path=env.get("PATH")) or program
    if program.lower().endswith(".py"):
        return [sys.executable, program, *arguments]
    return [program, *arguments]


def run_process(
    argv: Sequence[str],
    *,
    cwd: Path,
    env: Mapping[str, str] | None = None,
    timeout_secs: float = 300.0,
    grace_secs: float = 5.0,
) -> ProcResult:
    """Run argv in a new session; on timeout or Ctrl-C end its whole process group."""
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
        command = list(argv)
        if IS_WINDOWS:
            command = _as_windows_starts_it(command, child_env)
            # The output is read as UTF-8 below. A Python program writes cp1252 to a file
            # there, and one that prints a check mark ends with a UnicodeEncodeError.
            child_env.setdefault("PYTHONIOENCODING", "utf-8")
        check_not_stopped()
        proc = subprocess.Popen(
            command,
            cwd=str(cwd),
            env=child_env,
            stdin=subprocess.DEVNULL,
            stdout=stdout_f,
            stderr=stderr_f,
            **popen_kwargs,  # type: ignore[arg-type]
        )
        timed_out = False
        try:
            _running.add(proc)
            try:
                _wait(proc, timeout_secs)
            except subprocess.TimeoutExpired:
                timed_out = True
                _end_process(proc, grace_secs)
            else:
                if os.name == "posix":
                    _kill_process_group(proc)
        except KeyboardInterrupt:
            _end_process(proc, grace_secs)
            raise
        finally:
            _running.discard(proc)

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
