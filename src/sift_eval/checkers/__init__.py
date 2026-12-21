from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from sift_eval.models import CheckResult, CheckSpec, RunRecord, TaskSpec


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


def register_checker(name: str, fn: CheckerFn) -> None:
    _REGISTRY[name] = fn


def _ensure_loaded() -> None:
    if _REGISTRY:
        return
    from sift_eval.checkers.command import check_command
    from sift_eval.checkers.diff_guard import check_diff_guard
    from sift_eval.checkers.output import check_output
    from sift_eval.checkers.test_truth import check_test_truth

    register_checker("diff_guard", check_diff_guard)
    register_checker("test_truth", check_test_truth)
    register_checker("command", check_command)
    register_checker("output", check_output)


def run_builtin_check(check: CheckSpec, ctx: CheckContext) -> CheckResult:
    _ensure_loaded()
    fn = _REGISTRY.get(check.type)
    if fn is None:
        return CheckResult(
            name=check.name,
            type=check.type,
            layer=check.layer,
            verdict="error",
            notes=f"Unknown checker type: {check.type!r}",
        )
    return fn(check, ctx)
