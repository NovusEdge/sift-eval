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
_LOADED: bool = False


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
        return CheckResult(
            name=check.name,
            type=check.type,
            layer=check.layer,
            verdict="error",
            notes=f"Unknown checker type: {check.type!r}",
        )
    return fn(check, ctx)
