from __future__ import annotations

from pathlib import Path

from sift_eval.checkers import CheckContext, error_result
from sift_eval.models import CheckResult, CheckSpec
from sift_eval.outside_workspace import overlay_reads
from sift_eval.store import load_trace

_CALLS_NAMED = 5


def check_overlay_guard(check: CheckSpec, ctx: CheckContext) -> CheckResult:
    """Fail a trial whose agent named its task's overlay folder in a tool call."""

    def passed(notes: str) -> CheckResult:
        return CheckResult(
            name=check.name,
            type=check.type,
            layer=check.layer,
            verdict="pass",
            score=1.0,
            notes=notes,
        )

    # Where the folder was when the trial ran. A trial saved without it is read against
    # where the task keeps its overlay now.
    overlay = ctx.run.task_snapshot.get("overlay") or ctx.task.overlay
    if not overlay:
        return passed("the task has no overlay, so there is nothing to guard")
    if ctx.run.config_snapshot.get("sandbox"):
        # Its trace holds the sandbox's paths, which mean nothing on this machine.
        return passed("the trial ran in a sandbox, which decides what the agent can read")

    trace_path = ctx.run_dir / "trace.jsonl"
    if not trace_path.is_file():
        return error_result(
            check, "trace.jsonl is missing, so the agent's tool calls cannot be read"
        )
    events, bad_lines = load_trace(trace_path)
    ran_in = (ctx.run.workspace or {}).get("path")
    calls = overlay_reads(events, Path(str(overlay)), Path(str(ran_in)) if ran_in else None)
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
            notes=f"a tool call names the overlay folder, where the hidden tests are: {named}{more}",
            details={
                "calls": [
                    {"turn": call.turn, "tool": call.tool, "paths": call.paths} for call in calls
                ]
            },
            # The calls are in the record, and more of the record could only add to them.
            assumptions=[],
        )
    if bad_lines:
        # A missing line could hold such a call.
        return error_result(check, f"trace.jsonl has {bad_lines} unreadable line(s)")
    if not any(event.get("type") == "tool_call" and event.get("args") for event in events):
        # Nothing to read: a runner that records no steps, or a parser that kept the tools'
        # names without their arguments. A pass would say the agent stayed out. Not an
        # error: a trial in which the agent did nothing must still fail by its other
        # checks, and an error would hide that fail.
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
    return passed("no tool call names the overlay folder")
