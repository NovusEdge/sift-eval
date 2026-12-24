from __future__ import annotations

from pathlib import Path

from sift_eval.checkers import CheckContext
from sift_eval.checkers.folder_guard import guard_folder, passed_result
from sift_eval.models import CheckResult, CheckSpec


def check_overlay_guard(check: CheckSpec, ctx: CheckContext) -> CheckResult:
    """Fail a trial whose agent named its task's overlay folder in a tool call."""
    # Where the folder was when the trial ran, None for a task that had none. Only a
    # trial saved before the snapshot held the key is read against the task's overlay now.
    overlay = ctx.run.task_snapshot.get("overlay", ctx.task.overlay)
    if not overlay:
        return passed_result(check, "the task has no overlay, so there is nothing to guard")
    return guard_folder(
        check,
        ctx,
        Path(str(overlay)),
        fail_says="a tool call names the overlay folder, where the hidden tests are",
        no_call_names="the overlay folder",
    )
