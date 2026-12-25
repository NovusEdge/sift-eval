from __future__ import annotations

from pathlib import Path

from sift_eval.checkers import CheckContext, error_result
from sift_eval.checkers.folder_guard import guard_folder
from sift_eval.models import CheckResult, CheckSpec


def check_eval_guard(check: CheckSpec, ctx: CheckContext) -> CheckResult:
    """Fail a trial whose agent named the eval folder, outside its own folders, in a tool call."""
    # Where the folder was when the trial ran: the trace holds the paths of that time.
    eval_folder = Path(ctx.run.suite_dir) if ctx.run.suite_dir else ctx.suite_dir
    if eval_folder is None:
        return error_result(
            check, "run.json has no suite_dir, so the eval folder to search for is not known"
        )
    trial_folder = ctx.copied_from or ctx.run_dir
    if ctx.suite_dir is not None and trial_folder.is_relative_to(ctx.suite_dir):
        # The eval may have moved since, and the trial folder with it.
        trial_folder = eval_folder / trial_folder.relative_to(ctx.suite_dir)
    own_folders = [trial_folder]
    workspace = (ctx.run.workspace or {}).get("path")
    if workspace:
        own_folders.append(Path(str(workspace)))
    return guard_folder(
        check,
        ctx,
        eval_folder,
        own_folders=own_folders,
        trial_folder=trial_folder,
        fail_says="a tool call names the eval folder",
        no_call_names="the eval folder outside the trial's own folders",
    )
