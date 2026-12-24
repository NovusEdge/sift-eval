from __future__ import annotations

import os
import shlex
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
    for, it is an empty folder of the check's own, removed when the ``with`` ends.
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
    elif ctx.workspace is not None:
        yield sandbox_argv(ctx, raw_cmd), cwd
    else:
        # A check's command may leave files it made unremovable; that is no grading error.
        with tempfile.TemporaryDirectory(
            prefix="sift-no-workspace-", ignore_cleanup_errors=True
        ) as empty:
            yield sandbox_argv(replace(ctx, workspace=Path(empty)), raw_cmd), cwd


def runs_in_sandbox(check: CheckSpec, ctx: CheckContext) -> bool:
    return ctx.sandbox is not None and check.use_sandbox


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
    from sift_eval.checkers.test_truth import check_test_truth
    from sift_eval.checkers.trajectory import check_trajectory

    _REGISTRY.setdefault("diff_guard", check_diff_guard)
    _REGISTRY.setdefault("test_truth", check_test_truth)
    _REGISTRY.setdefault("command", check_command)
    _REGISTRY.setdefault("ael", check_ael)
    _REGISTRY.setdefault("output", check_output)
    _REGISTRY.setdefault("trajectory", check_trajectory)
    _REGISTRY.setdefault("decision_model", check_decision_model)
    _LOADED = True


def run_builtin_check(check: CheckSpec, ctx: CheckContext) -> CheckResult:
    _ensure_loaded()
    fn = _REGISTRY.get(check.type)
    if fn is None:
        return error_result(check, f"Unknown checker type: {check.type!r}")
    return fn(check, ctx)
