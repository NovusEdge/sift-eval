"""Listing an eval's saved trials, and reading one of them."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from sift_eval.batches import batch_name, batch_names
from sift_eval.metrics import current_grader_hash
from sift_eval.models import GradeRecord, RunRecord, SuiteSpec
from sift_eval.patch import read_patch
from sift_eval.store import (
    _validate_name,
    discover_runs,
    load_json,
    read_grade,
    read_human_annotations,
    run_dir_for,
)
from sift_eval.undecided import record_gaps


class TrialNotFoundError(LookupError):
    """No saved trial is at this address."""


class TrialAddressError(ValueError):
    """The names cannot be those of a saved trial."""


def _validate_config_slug(slug: str) -> None:
    config, at, model = slug.partition("@")
    _validate_name(config, "config" if at else "config_slug")
    if at:
        _validate_name(model, "model")


def find_trial_dir(suite: SuiteSpec, task: str, config_slug: str, trial_id: str) -> Path:
    """The folder of one saved trial. The three names can come from a request, so they are
    checked before any file is looked at."""
    try:
        _validate_name(task, "task")
        _validate_config_slug(config_slug)
        _validate_name(trial_id, "trial_id")
    except ValueError as exc:
        raise TrialAddressError(str(exc)) from exc
    suite_root = (suite.runs_dir / suite.name).resolve()
    trial_dir = run_dir_for(suite.runs_dir, suite.name, task, config_slug, trial_id).resolve()
    if not trial_dir.is_relative_to(suite_root):
        raise TrialAddressError("Trial path escapes suite runs directory")
    if not (trial_dir / "run.json").is_file():
        places = [
            f"task {path.parts[-4]} and config {path.parts[-3]}"
            for path in sorted(suite_root.glob(f"*/*/{trial_id}/run.json"))
        ]
        where = f". There is one with this id under {'; '.join(places)}" if places else ""
        raise TrialNotFoundError(f"Trial not found{where}")
    return trial_dir


def _cost_usd(run: RunRecord) -> float | None:
    cost = (run.usage or {}).get("cost_usd")
    if isinstance(cost, bool) or not isinstance(cost, (int, float)):
        return None
    return float(cost)


def trial_reason(run: RunRecord, grade: GradeRecord | None) -> str | None:
    """Why a trial that did not pass did not, in a few words. None for a pass, and when the
    record says nothing.

    The order is that of `verdictReason` in ui/src/screens/failures/trialRecord.ts, which fills
    the trial screen's reason box; ui/src/screens/failures/reasonCases.json is checked against
    both.
    """
    verdict = grade.verdict if grade is not None else "error"
    if verdict == "pass":
        return None
    # sift fails a trial whose agent errored before it looks at the checks.
    if run.status == "agent_error":
        if run.timed_out:
            return "timed out"
        if (run.error or "").startswith("Workspace diff capture failed"):
            return "diff not captured"
        return "agent crashed"
    checks = grade.checks if grade is not None else []
    for check in checks:
        if check.counted and check.verdict == verdict:
            return check.name
    note = run.error
    if note is None:
        note = ", ".join(grade.checker_errors) if grade is not None else ""
    if not note:
        return None
    return "run failed" if run.error else "grader failed"


def list_trials(
    suite: SuiteSpec,
    grader_name: str,
    *,
    status: str | None = None,
    verdict: str | None = None,
    **filters: Any,
) -> list[dict[str, Any]]:
    """The saved trials that match, newest first. `filters` are those of `discover_runs`."""
    names = batch_names(suite.runs_dir / suite.name)
    trials: list[dict[str, Any]] = []
    for trial_dir, run in discover_runs(suite.runs_dir, suite.name, **filters)[0]:
        if status is not None and run.status != status:
            continue
        grade = read_grade(trial_dir, grader_name) if run.status != "infra_error" else None
        trial_verdict = grade.verdict if grade is not None else "ungraded"
        if verdict is not None and trial_verdict != verdict:
            continue
        trials.append(
            {
                "task": run.task,
                "config": run.config,
                "config_slug": run.config_slug,
                "trial_id": run.trial_id,
                "batch_id": run.batch_id,
                "batch_name": names.get(run.batch_id or ""),
                "experiment": run.experiment,
                "agent_id": run.agent_id,
                "status": run.status,
                "verdict": trial_verdict,
                "reason": trial_reason(run, grade),
                "duration_ms": run.duration_ms,
                "cost_usd": _cost_usd(run),
                "started_at": run.started_at,
                "human_annotations_count": len(read_human_annotations(trial_dir)),
                "record_gaps": record_gaps(trial_dir, run),
            }
        )
    trials.sort(
        key=lambda t: (t["started_at"], t["task"], t["config_slug"], t["trial_id"]),
        reverse=True,
    )
    return trials


def trial_record(suite: SuiteSpec, grader_name: str, trial_dir: Path) -> dict[str, Any]:
    """A trial's record, its grade and its reviews, without the diff, output and trace."""
    run = RunRecord.from_dict(load_json(trial_dir / "run.json"))
    grade = read_grade(trial_dir, grader_name) if run.status != "infra_error" else None
    grader = suite.graders.get(grader_name)
    is_stale = (
        grade is not None
        and grader is not None
        and grade.grader_hash != current_grader_hash(suite, grader, run.task, run.task_snapshot)
    )
    return {
        "run": {**run.to_dict(), "agent_id": run.agent_id},
        "batch_name": batch_name(suite.runs_dir / suite.name, run.batch_id),
        "grade": grade.to_dict() if grade is not None else None,
        "stale": is_stale,
        "human_annotations": read_human_annotations(trial_dir),
    }


def trial_diff(trial_dir: Path) -> str:
    # read_patch keeps a carriage return inside a line from becoming a line break, which
    # a diff viewer would show as lines the agent never changed.
    patch = trial_dir / "diff.patch"
    return read_patch(patch) if patch.is_file() else ""


def trial_prompt(trial_dir: Path) -> str:
    """What the trial's agent was asked, as saved with the trial. The eval's task can have
    been changed or removed since."""
    run = RunRecord.from_dict(load_json(trial_dir / "run.json"))
    return str(run.task_snapshot.get("prompt") or "")


def read_text_if_exists(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""
