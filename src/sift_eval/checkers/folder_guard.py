"""The verdict `overlay_guard` and `eval_guard` share: did a tool call name a folder."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

from sift_eval.checkers import CheckContext, error_result
from sift_eval.models import CheckResult, CheckSpec
from sift_eval.outside_workspace import calls_naming_folder
from sift_eval.store import load_trace

_CALLS_NAMED = 5


def passed_result(check: CheckSpec, notes: str) -> CheckResult:
    return CheckResult(
        name=check.name,
        type=check.type,
        layer=check.layer,
        verdict="pass",
        score=1.0,
        notes=notes,
    )


def guard_folder(
    check: CheckSpec,
    ctx: CheckContext,
    folder: Path,
    *,
    own_folders: Iterable[Path] = (),
    trial_folder: Path | None = None,
    fail_says: str,
    no_call_names: str,
) -> CheckResult:
    """Fail a trial with a tool call that names ``folder``, apart from ``own_folders``.

    ``trial_folder`` is where the trial folder was when the trial ran, if not where it is now.
    """
    # A sandbox decides what the agent can read, and its trace holds the sandbox's own
    # paths. A wrapper that leaves the disk in view does not hide the folder, and there
    # it can still be named by its path on this machine. So that path is searched for
    # either way, and under a sandbox nothing else is asked of the trace.
    in_sandbox = bool(ctx.run.config_snapshot.get("sandbox"))
    by_the_sandbox = f"the trial ran in a sandbox, and no tool call names {no_call_names}"

    trace_path = ctx.run_dir / "trace.jsonl"
    if not trace_path.is_file():
        if in_sandbox:
            return passed_result(check, by_the_sandbox)
        return error_result(
            check, "trace.jsonl is missing, so the agent's tool calls cannot be read"
        )
    events, bad_lines = load_trace(trace_path)
    # A relative path in a sandbox's trace is relative to a folder inside the sandbox.
    if in_sandbox:
        ran_in = None
    elif ctx.run.workspace is not None:
        ran_in = ctx.run.workspace.get("path")
    else:
        # With no workspace a runner is started in the trial folder. A Python target
        # runs where its caller does, and its config usually names no runner.
        trial_folder = trial_folder or ctx.copied_from or ctx.run_dir
        ran_in = trial_folder if ctx.run.config_snapshot.get("runner") else None
    calls = calls_naming_folder(
        events, folder, Path(str(ran_in)) if ran_in else None, own_folders=own_folders
    )
    if calls:
        named = "; ".join(
            f"{call.tool} in turn {call.turn}: {', '.join(call.paths)}"
            for call in calls[:_CALLS_NAMED]
        )
        more = f"; and {len(calls) - _CALLS_NAMED} more" if len(calls) > _CALLS_NAMED else ""
        return CheckResult(
            name=check.name,
            type=check.type,
            layer=check.layer,
            verdict="fail",
            score=0.0,
            notes=f"{fail_says}: {named}{more}",
            details={
                "calls": [
                    {"turn": call.turn, "tool": call.tool, "paths": call.paths} for call in calls
                ]
            },
            # The calls are in the record, and more of the record could only add to them.
            assumptions=[],
        )
    if in_sandbox:
        return passed_result(check, by_the_sandbox)
    if bad_lines:
        # A missing line could hold such a call.
        return error_result(check, f"trace.jsonl has {bad_lines} unreadable line(s)")
    if not any(event.get("type") == "tool_call" and event.get("args") for event in events):
        # Nothing to read: a trace sift wrote for a run that reported no steps, or a
        # parser that kept the tools' names without their arguments. A pass would say the
        # agent stayed out. Not an error: a trial in which the agent did nothing must
        # still fail by its other checks, and an error would hide that fail.
        return CheckResult(
            name=check.name,
            type=check.type,
            layer=check.layer,
            verdict="uncertain",
            score=None,
            notes=(
                "trace.jsonl records no tool call with its arguments, so nothing shows "
                "what the agent opened"
            ),
        )
    return passed_result(check, f"no tool call names {no_call_names}")
