from __future__ import annotations

import os
import shlex
import shutil
import tempfile
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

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
        raw_cmd = shlex.split(cmd_str)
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
            shutil.rmtree(empty, ignore_errors=True)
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
    from sift_eval.checkers.output import check_output
    from sift_eval.checkers.overlay_guard import check_overlay_guard
    from sift_eval.checkers.test_truth import check_test_truth
    from sift_eval.checkers.trajectory import check_trajectory

    _REGISTRY.setdefault("diff_guard", check_diff_guard)
    _REGISTRY.setdefault("test_truth", check_test_truth)
    _REGISTRY.setdefault("command", check_command)
    _REGISTRY.setdefault("ael", check_ael)
    _REGISTRY.setdefault("output", check_output)
    _REGISTRY.setdefault("trajectory", check_trajectory)
    _REGISTRY.setdefault("decision_model", check_decision_model)
    _REGISTRY.setdefault("overlay_guard", check_overlay_guard)
    _LOADED = True


def run_builtin_check(check: CheckSpec, ctx: CheckContext) -> CheckResult:
    _ensure_loaded()
    fn = _REGISTRY.get(check.type)
    if fn is None:
        return error_result(check, f"Unknown checker type: {check.type!r}")
    return fn(check, ctx)
