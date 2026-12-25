from __future__ import annotations

import errno
import fnmatch
import os
import secrets
import shutil
import stat
import tempfile
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field, replace
from pathlib import Path, PurePosixPath
from typing import Any

from sift_eval.cross_os import command_words, is_folder_itself, remove_folder
from sift_eval.models import CheckResult, CheckSpec, RunRecord, TaskSpec
from sift_eval.proc import build_sandbox_argv


@dataclass(frozen=True)
class CheckContext:
    run_dir: Path
    run: RunRecord
    task: TaskSpec
    grade_artifacts_dir: Path
    workspace: Path | None = None
    sandbox: Path | None = None
    passthrough_env: Sequence[str] = ()
    config_env: Mapping[str, str] | None = None
    # The eval folder the trial is graded from, which may not be where it ran.
    suite_dir: Path | None = None
    # Where the trial is kept, when `run_dir` is a copy of it. The trace has these paths.
    copied_from: Path | None = None
    # Filled by `save_check_log`: each log of this check that could not be saved, with why.
    unsaved_logs: list[str] = field(default_factory=list)


CheckerFn = Callable[[CheckSpec, CheckContext], CheckResult]

_REGISTRY: dict[str, CheckerFn] = {}
_LOADED: bool = False


def error_result(check: CheckSpec, notes: str, **fields: Any) -> CheckResult:
    return CheckResult(
        name=check.name,
        type=check.type,
        layer=check.layer,
        verdict="error",
        notes=notes,
        **fields,
    )


def diff_truncated_result(check: CheckSpec) -> CheckResult:
    return CheckResult(
        name=check.name,
        type=check.type,
        layer=check.layer,
        verdict="fail",
        score=0.0,
        notes="Agent diff truncated (exceeded max_diff_bytes cap)",
        details={"diff_truncated": True},
    )


def matches_any_glob(path_str: str, patterns: list[str]) -> bool:
    posix = PurePosixPath(path_str).as_posix()
    for pat in patterns:
        if fnmatch.fnmatch(posix, pat):
            return True
        if pat.endswith("/**") and (posix == pat[:-3] or posix.startswith(pat[:-3] + "/")):
            return True
    return False


def build_checker_env(ctx: CheckContext) -> dict[str, str]:
    env = dict(os.environ)
    if ctx.config_env:
        env.update(ctx.config_env)
    env["SIFT_RUN_DIR"] = str(ctx.run_dir)
    env["SIFT_TRIAL"] = ctx.run.trial_id
    if ctx.workspace is not None:
        env["SIFT_WORKSPACE"] = str(ctx.workspace)
    else:
        env.pop("SIFT_WORKSPACE", None)
    forward_keys = list(dict.fromkeys([*ctx.passthrough_env, *(ctx.config_env or {}).keys()]))
    if forward_keys:
        env["SIFT_PASSTHROUGH_ENV"] = ",".join(forward_keys)
    else:
        env.pop("SIFT_PASSTHROUGH_ENV", None)
    return env


def split_command(check: CheckSpec, label: str) -> list[str] | CheckResult:
    raw_cmd_val = check.config.get("cmd")
    cmd_str = raw_cmd_val.strip() if isinstance(raw_cmd_val, str) else ""
    if not cmd_str:
        return error_result(check, f"{label} check missing 'cmd'")
    try:
        raw_cmd = command_words(cmd_str)
    except ValueError as exc:
        return error_result(check, f"Invalid {label} cmd: {exc}")
    if not raw_cmd:
        return error_result(check, f"{label} check missing 'cmd'")
    return raw_cmd


def sandbox_argv(ctx: CheckContext, raw_cmd: list[str]) -> list[str]:
    assert ctx.workspace is not None
    return build_sandbox_argv(
        ctx.sandbox,
        mode="checker",
        workspace=ctx.workspace,
        run_dir=ctx.run_dir,
        cmd=raw_cmd,
    )


@contextmanager
def prepared_command(
    check: CheckSpec, ctx: CheckContext, label: str
) -> Iterator[tuple[list[str], Path] | CheckResult]:
    """The argv and working folder of a check's command, to be run inside the ``with``.

    A sandbox wrapper is always given a workspace. For a check that sift rebuilt none
    for, it is an empty folder of the check's own, removed when the ``with`` ends, and
    the command is started in the trial folder as the sandbox shows it.
    """
    if check.needs_workspace and ctx.workspace is None:
        yield error_result(
            check, f"{label} check has needs_workspace=true but no workspace is available"
        )
        return
    raw_cmd = split_command(check, label)
    if isinstance(raw_cmd, CheckResult):
        yield raw_cmd
        return
    cwd = ctx.workspace if (check.needs_workspace and ctx.workspace is not None) else ctx.run_dir
    if not runs_in_sandbox(check, ctx):
        yield raw_cmd, cwd
        return
    if ctx.workspace is not None:
        yield sandbox_argv(ctx, _checked_in_sandbox(raw_cmd, starts_in_trial_folder=False)), cwd
        return
    try:
        empty = Path(tempfile.mkdtemp(prefix="sift-no-workspace-"))
    except OSError as exc:
        yield error_result(check, f"{label} check could not get a folder for the sandbox: {exc}")
        return
    try:
        in_sandbox = _checked_in_sandbox(raw_cmd, starts_in_trial_folder=True)
        yield sandbox_argv(replace(ctx, workspace=empty), in_sandbox), cwd
    finally:
        # The command can leave folders too deep to walk (a RecursionError up to Python
        # 3.11) or owned by another user id. The folder is then left where it is: an
        # error here would end the grading of every trial after this one.
        try:
            remove_folder(empty, ignore_errors=True)
        except (OSError, RecursionError):
            pass


def runs_in_sandbox(check: CheckSpec, ctx: CheckContext) -> bool:
    return ctx.sandbox is not None and check.use_sandbox


_SANDBOX_LACKS_EXIT_CODE = 97
_SANDBOX_LACKS = "sift: the sandbox does not hold"
# Runs in the sandbox ahead of a check's command. Arguments: a count, that many file
# paths, "cd" or "stay", then the command. Without it a script the sandbox does not hold
# is answered by whatever the image starts in its place: `python3 /eval/check.py` exits 2
# and an entrypoint that hands the path to node exits 1, which an exec check reads as
# uncertain and fail. A check without a workspace is started in the trial folder, as it
# is outside a sandbox; a container starts it in the empty workspace, where
# `! grep -q secret output.txt` passes because the file is not there.
_IN_SANDBOX_PREAMBLE = (
    'n=$1; shift; while [ "$n" -gt 0 ]; do [ -e "$1" ] || '
    f'{{ echo "{_SANDBOX_LACKS} $1" >&2; exit {_SANDBOX_LACKS_EXIT_CODE}; }}; '
    'shift; n=$((n-1)); done; '
    'if [ "$1" = cd ]; then cd "$SIFT_RUN_DIR" || '
    f'{{ echo "{_SANDBOX_LACKS} the trial folder" >&2; exit {_SANDBOX_LACKS_EXIT_CODE}; }}; fi; '
    'shift; exec "$@"'
)


def _checked_in_sandbox(raw_cmd: list[str], *, starts_in_trial_folder: bool) -> list[str]:
    # A file of the person's machine that the command names: an exec checker's script,
    # which sift resolved to its path beside the grader file, or an interpreter.
    host_files = [token for token in raw_cmd if os.path.isabs(token) and os.path.isfile(token)]
    if not host_files and not starts_in_trial_folder:
        return raw_cmd
    return [
        "sh",
        "-c",
        _IN_SANDBOX_PREAMBLE,
        "sift-check",
        str(len(host_files)),
        *host_files,
        "cd" if starts_in_trial_folder else "stay",
        *raw_cmd,
    ]


def what_the_sandbox_lacks(
    check: CheckSpec, ctx: CheckContext, exit_code: int, stderr: str
) -> str | None:
    """Why a check's command was not started in the sandbox, when that is what happened."""
    if exit_code != _SANDBOX_LACKS_EXIT_CODE or not runs_in_sandbox(check, ctx):
        return None
    said = [line for line in stderr.splitlines() if line.startswith(_SANDBOX_LACKS)]
    if not said:
        return None
    return (
        f"{said[-1].removeprefix('sift: ')}, so the check's command was not started. "
        "Make it reachable in the sandbox, or set use_sandbox = false on this check"
    )


# O_PATH where there is one: a folder is then entered without the right to list it, which
# a command can take away (`chmod 0311` on the trial folder).
_A_FOLDER = getattr(os, "O_PATH", os.O_RDONLY) | getattr(os, "O_DIRECTORY", 0)
_A_REAL_FOLDER = _A_FOLDER | getattr(os, "O_NOFOLLOW", 0)


def save_check_log(ctx: CheckContext, file_name: str, text: str) -> Path:
    """Save a check's log as a new plain file in the grading's artifacts folder, and
    return its path.

    The check's command ran with the trial folder in reach, so nothing below it is taken
    for what sift made. Each folder below the trial folder is opened without following
    a link, and the log replaces whatever has its name: opened where it lay, a FIFO made
    sift wait for good and a link made it overwrite the link's target.

    A log that cannot be saved this way is not saved, and nothing is raised: the check
    has its answer by now, and an error here would end the grading of every later
    trial. The reason goes into `ctx.unsaved_logs`, and the path is returned all the same.
    """
    path = ctx.grade_artifacts_dir / file_name
    write = _write_below_real_folders if os.open in os.supports_dir_fd else _write_by_path
    try:
        write(ctx, file_name, text)
    except (OSError, RecursionError) as exc:
        reason = exc.strerror if isinstance(exc, OSError) and exc.strerror else type(exc).__name__
        ctx.unsaved_logs.append(f"{file_name} ({reason})")
    return path


def _folders_to_artifacts(ctx: CheckContext) -> tuple[Path, tuple[str, ...]]:
    """The trial folder, and the names of the folders from there to the artifacts."""
    try:
        below = ctx.grade_artifacts_dir.relative_to(ctx.run_dir).parts
    except ValueError:
        below = ()
    if below:
        return ctx.run_dir, below
    # Not a grading's folder: a CheckContext put together by hand.
    ctx.grade_artifacts_dir.parent.mkdir(parents=True, exist_ok=True)
    return ctx.grade_artifacts_dir.parent, (ctx.grade_artifacts_dir.name,)


def _write_by_path(ctx: CheckContext, file_name: str, text: str) -> None:
    """`_write_below_real_folders` for Windows, which cannot hold a folder open and work
    below it. So a process that the check's command left running can still put a link in
    a folder's place between the look at it and the write.
    """
    folder, below = _folders_to_artifacts(ctx)
    for part in below:
        folder = folder / part
        if folder == ctx.grade_artifacts_dir:
            folder.mkdir(exist_ok=True)
        if not is_folder_itself(os.lstat(folder)):
            raise NotADirectoryError(errno.ENOTDIR, os.strerror(errno.ENOTDIR), str(folder))
    log_path = folder / file_name
    unfinished = folder / f".{secrets.token_hex(8)}.tmp"
    try:
        with unfinished.open("x", encoding="utf-8") as log:
            log.write(text)
        if not log_path.is_dir():
            os.replace(unfinished, log_path)
            return
        # Windows replaces neither a folder nor a link to one.
        left_there = folder / f".{secrets.token_hex(8)}.left-at-the-logs-name"
        log_path.rename(left_there)
        os.replace(unfinished, log_path)
        with suppress(OSError, RecursionError):
            if is_folder_itself(os.lstat(left_there)):
                remove_folder(left_there)
            else:
                left_there.unlink()
    except BaseException:
        with suppress(OSError):
            unfinished.unlink()
        raise


def _write_below_real_folders(ctx: CheckContext, file_name: str, text: str) -> None:
    start, below = _folders_to_artifacts(ctx)
    open_folders: list[int] = []
    try:
        # A link is followed here only: a trial folder may be one, moved to another disk.
        open_folders.append(os.open(start, _A_FOLDER))
        *made_by_the_grading, artifacts = below
        for part in made_by_the_grading:
            # Not made here when missing: a trial folder swapped for another trial's
            # would get this grading's folders.
            open_folders.append(os.open(part, _A_REAL_FOLDER, dir_fd=open_folders[-1]))
        try:
            os.mkdir(artifacts, dir_fd=open_folders[-1])
        except FileExistsError:
            pass
        in_artifacts = os.open(artifacts, _A_REAL_FOLDER, dir_fd=open_folders[-1])
        open_folders.append(in_artifacts)
        try:
            # The command may have taken the right to write here (`chmod 555 artifacts`).
            mode = stat.S_IMODE(os.fstat(in_artifacts).st_mode)
            os.chmod(".", mode | stat.S_IRWXU, dir_fd=in_artifacts)
        except OSError:
            pass
        # Without the log's name in it: a check name near the 255 limit would pass it.
        unfinished = f".{secrets.token_hex(8)}.tmp"
        fd = os.open(
            unfinished,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
            0o666,
            dir_fd=in_artifacts,
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as log:
                log.write(text)
            try:
                os.replace(unfinished, file_name, src_dir_fd=in_artifacts, dst_dir_fd=in_artifacts)
            except IsADirectoryError:
                # A folder at the log's name is renamed, which works where removing it
                # does not: one that is locked inside, 3,000 levels deep, or refilled by
                # a process the command left running. Then it is removed if it can be.
                left_there = f".{secrets.token_hex(8)}.left-at-the-logs-name"
                os.rename(file_name, left_there, src_dir_fd=in_artifacts, dst_dir_fd=in_artifacts)
                os.replace(unfinished, file_name, src_dir_fd=in_artifacts, dst_dir_fd=in_artifacts)
                try:
                    shutil.rmtree(left_there, dir_fd=in_artifacts)
                except (OSError, RecursionError):
                    pass
        except BaseException:
            try:
                os.unlink(unfinished, dir_fd=in_artifacts)
            except OSError:
                pass
            raise
    finally:
        for folder in open_folders:
            os.close(folder)


def register_checker(name: str, fn: CheckerFn) -> None:
    _REGISTRY[name] = fn


def _ensure_loaded() -> None:
    global _LOADED
    if _LOADED:
        return
    from sift_eval.checkers.ael import check_ael
    from sift_eval.checkers.command import check_command
    from sift_eval.checkers.decision_model import check_decision_model
    from sift_eval.checkers.diff_guard import check_diff_guard
    from sift_eval.checkers.eval_guard import check_eval_guard
    from sift_eval.checkers.output import check_output
    from sift_eval.checkers.overlay_guard import check_overlay_guard
    from sift_eval.checkers.own_tests import check_own_tests
    from sift_eval.checkers.test_truth import check_test_truth
    from sift_eval.checkers.trajectory import check_trajectory

    _REGISTRY.setdefault("diff_guard", check_diff_guard)
    _REGISTRY.setdefault("test_truth", check_test_truth)
    _REGISTRY.setdefault("own_tests", check_own_tests)
    _REGISTRY.setdefault("command", check_command)
    _REGISTRY.setdefault("ael", check_ael)
    _REGISTRY.setdefault("output", check_output)
    _REGISTRY.setdefault("trajectory", check_trajectory)
    _REGISTRY.setdefault("decision_model", check_decision_model)
    _REGISTRY.setdefault("overlay_guard", check_overlay_guard)
    _REGISTRY.setdefault("eval_guard", check_eval_guard)
    _LOADED = True


def run_builtin_check(check: CheckSpec, ctx: CheckContext) -> CheckResult:
    _ensure_loaded()
    fn = _REGISTRY.get(check.type)
    if fn is None:
        return error_result(check, f"Unknown checker type: {check.type!r}")
    return fn(check, ctx)
