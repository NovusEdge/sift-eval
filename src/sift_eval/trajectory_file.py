"""Write a trial's steps as an ATIF 2.0 trajectory file.

ATIF is the Agent Trajectory Interchange Format (https://github.com/harbor-framework/atif).
The `atif` package does the conversion from each agent program's own log, and is only
present when sift was installed with the `trajectory` extra. Without it no file is written.
"""

from __future__ import annotations

import importlib.util
import json
import math
from pathlib import Path
from typing import Any

from sift_eval.trajectory_pi import pi_events

TRAJECTORY_FILE = "trajectory.atif.jsonl"

# Agent programs the atif package converts itself, by the name of its adapter.
_ADAPTER_FORMATS = {"claude": "claude-code", "codex": "codex"}
_CONVERTED_PROGRAMS = {*_ADAPTER_FORMATS, "pi"}
# ATIF keys an extension by a reverse-DNS name its writer owns.
_EXTENSION = "dev.sift-eval"

_JsonLine = tuple[bytes, dict[str, Any]]


def trajectory_available() -> bool:
    """Whether the `trajectory` extra is installed."""
    return all(importlib.util.find_spec(name) is not None for name in ("atif", "pydantic"))


def _json_objects(raw_output: str) -> list[_JsonLine]:
    """Each JSON object the program printed, with the line to hand to an adapter.

    The line is written again in ASCII because the adapters split their input with
    `splitlines`, which also breaks on U+2028 and U+0085. JSON allows both raw inside a
    string, so a tool result holding one would be cut in two and dropped.
    """
    objects = []
    for line in raw_output.split("\n"):
        try:
            parsed = json.loads(line)
        except ValueError:
            continue
        if isinstance(parsed, dict):
            objects.append((json.dumps(parsed).encode("ascii"), parsed))
    return objects


def _patch_event(
    session_id: str, trajectory_id: str, name: str, timestamp: str, patch: dict[str, Any]
) -> dict[str, Any]:
    return {
        "type": "event",
        "session_id": session_id,
        "trajectory_id": trajectory_id,
        "event": {
            "event_id": f"{trajectory_id}:sift-{name}",
            "timestamp": timestamp,
            "trajectory": patch,
        },
    }


def _claude_init(objects: list[_JsonLine]) -> _JsonLine | None:
    for line, obj in objects:
        if obj.get("type") == "system" and obj.get("subtype") == "init":
            return line, obj
    return None


def _claude_loaded(objects: list[_JsonLine]) -> dict[str, Any]:
    """Names of the tools, MCP servers and skills Claude Code says it loaded."""
    init = _claude_init(objects)
    if init is None:
        return {}
    loaded = {}
    for field in ("tools", "mcp_servers", "skills"):
        entries = init[1].get(field)
        # Tools and skills are listed as names, MCP servers as objects with a name.
        names = [
            entry.get("name") if isinstance(entry, dict) else entry
            for entry in (entries if isinstance(entries, list) else [])
        ]
        if names and all(isinstance(name, str) for name in names):
            loaded[field] = [{"name": name} for name in names]
    return loaded


def _count(value: Any) -> float | None:
    """A reported amount, or None when it is not a finite number of zero or more."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        amount = float(value)
    except OverflowError:
        return None
    return amount if math.isfinite(amount) and amount >= 0 else None


def _claude_reported_totals(objects: list[_JsonLine]) -> dict[str, Any]:
    """Session totals from Claude Code's last result line.

    The output token count has to come from here. Each reply line carries the usage as it
    stood when the reply began, so the adapter's sum of them is far below what was billed.
    """
    results = [obj for _, obj in objects if obj.get("type") == "result"]
    if not results:
        return {}
    totals: dict[str, Any] = {}
    cost = _count(results[-1].get("total_cost_usd"))
    if cost is not None:
        totals.update(total_cost_usd=cost, cost_source="reported")
    usage_by_model = results[-1].get("modelUsage")
    if isinstance(usage_by_model, dict) and usage_by_model:
        output_counts = [
            _count(usage.get("outputTokens")) if isinstance(usage, dict) else None
            for usage in usage_by_model.values()
        ]
        if all(count is not None for count in output_counts):
            totals["total_output_tokens"] = int(sum(output_counts))
    return totals


def _claude_call_owners(objects: list[_JsonLine]) -> dict[str, str | None]:
    """For each tool call id, the Agent call whose subagent made it, or None for the root."""
    owners: dict[str, str | None] = {}
    for _, obj in objects:
        message = obj.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        if obj.get("type") != "assistant" or not isinstance(content, list):
            continue
        for part in content:
            if isinstance(part, dict) and part.get("type") == "tool_use":
                owners[str(part.get("id"))] = obj.get("parent_tool_use_id") or None
    return owners


def _claude_events(objects: list[_JsonLine], succeeded: bool) -> list[dict[str, Any]]:
    """Events for a Claude Code stream, with each subagent as a trajectory of its own.

    The adapter puts a subagent's steps into its parent's trajectory. Claude Code marks them
    with `parent_tool_use_id`, the id of the Agent call that started the subagent, so they
    are converted apart from the parent's lines and linked back to that call.
    """
    import atif
    from atif import adapters

    root_lines = [line for line, obj in objects if not obj.get("parent_tool_use_id")]
    subagent_lines: dict[str, list[bytes]] = {}
    for line, obj in objects:
        parent_call = obj.get("parent_tool_use_id")
        if isinstance(parent_call, str) and parent_call:
            subagent_lines.setdefault(parent_call, []).append(line)

    events = list(adapters.iter_events_bytes(b"\n".join(root_lines), from_format="claude-code"))
    if not events:
        return []
    session_id = events[0]["session_id"]
    call_owners = _claude_call_owners(objects)
    # The init line names the model, which the adapter needs to label a subagent's steps.
    init = _claude_init(objects)
    init_lines = [init[0]] if init else []
    for parent_call, lines in subagent_lines.items():
        try:
            child = list(
                adapters.iter_events_bytes(
                    b"\n".join(init_lines + lines), from_format="claude-code"
                )
            )
        except atif.UnsupportedFormatError:
            # The adapter refuses lines that hold no step, such as a subagent cut off before
            # its first reply. The other trajectories are still worth keeping.
            continue
        if not child:
            continue
        child_id = f"{session_id}#{parent_call}"
        for event in child:
            event["trajectory_id"] = child_id
            event["event"]["event_id"] = f"{parent_call}:{event['event']['event_id']}"
        # A subagent can start another, so the parent is whichever trajectory made the call.
        owner = call_owners.get(parent_call)
        lineage = {
            "parent_trajectory_id": f"{session_id}#{owner}" if owner else session_id,
            "parent_reason": "subagent",
            "parent_action_id": parent_call,
        }
        # A failed or timed-out trial says nothing about how each subagent ended.
        if succeeded:
            lineage["status"] = "completed"
        first_timestamp = child[0]["event"]["timestamp"]
        events.append(_patch_event(session_id, child_id, "lineage", first_timestamp, lineage))
        events.extend(child)
    return events


def _set_session_totals(records: list[dict[str, Any]], totals: dict[str, Any]) -> None:
    """Put the totals the program reported into the session's summary.

    A patch event cannot carry them: a patch replaces `final_metrics`, which would drop the
    totals the package computes. The manifest in the first record repeats each session's
    summary, so both copies are set.
    """
    for record in records:
        if record.get("type") == "session":
            record["session"].setdefault("final_metrics", {}).update(totals)
        if record.get("type") == "meta":
            for session in record["meta"].get("manifest", {}).get("sessions", []):
                session["session"].setdefault("final_metrics", {}).update(totals)


def _convert(
    target: Path,
    *,
    program: str,
    raw_output: str,
    agent_version: str | None,
    requested_effort: str | None,
    requested_model: str | None,
    succeeded: bool,
    timed_out: bool,
) -> bool:
    """Write the trajectory file from the program's printed output. False if it has no step."""
    import atif
    from atif import adapters

    objects = _json_objects(raw_output)
    reported_totals: dict[str, Any] = {}
    agent_patch: dict[str, Any] = {"version": agent_version} if agent_version else {}
    if program == "claude":
        events = _claude_events(objects, succeeded)
        reported_totals = _claude_reported_totals(objects)
        agent_patch.update(_claude_loaded(objects))
    elif program == "pi":
        events = pi_events([obj for _, obj in objects])
    elif objects:
        lines = b"\n".join(line for line, _ in objects)
        events = list(adapters.iter_events_bytes(lines, from_format=_ADAPTER_FORMATS[program]))
    else:
        events = []
    if not events:
        return False
    # Claude Code and Codex do not print the effort they ran with, and Codex prints no model
    # name either, so the config's values stand in, marked as requested. pi prints both.
    requested: dict[str, str] = {}
    if requested_model and program == "codex":
        requested["name"] = requested_model
    if requested_effort and program != "pi":
        requested["reasoning_effort"] = requested_effort
    if requested:
        sources = {f"{field}_source": "requested" for field in requested}
        agent_patch["model"] = {**requested, "extensions": {_EXTENSION: sources}}

    session_id = events[0]["session_id"]
    status = "completed" if succeeded else ("cancelled" if timed_out else "failed")
    root_patch: dict[str, Any] = {"status": status}
    if agent_patch:
        root_patch["agent"] = agent_patch
    last_timestamp = events[-1]["event"]["timestamp"]
    events.append(_patch_event(session_id, session_id, "summary", last_timestamp, root_patch))
    for seq, event in enumerate(events, start=1):
        event["event"]["seq"] = seq

    meta = {"type": "meta", "meta": {"schema_version": "ATIF-v2.0", "document_type": "events"}}
    # The package consolidates an events document it has loaded, so the events go through
    # a file of their own first. The name is sift's own so a runner's file is never touched.
    events_file = target.with_name(".sift-trajectory.atif-e.jsonl")
    try:
        atif.write_raw_records([meta, *events], events_file)
        atif.dump(atif.hydrate(atif.consolidate(atif.load(events_file))), target)
    finally:
        events_file.unlink(missing_ok=True)
    if reported_totals:
        records = list(atif.iter_raw_records(target))
        _set_session_totals(records, reported_totals)
        atif.write_raw_records(records, target)
    return True


def trajectory_summary(run_dir: Path) -> dict[str, Any]:
    """What `run.json` repeats from the trajectory file, so a report need not open it.

    Read as plain JSON lines, so it also works where the `trajectory` extra is missing.
    Empty when there is no file or it has no trajectory.
    """
    try:
        text = (run_dir / TRAJECTORY_FILE).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return {}
    session_id = None
    root_model: dict[str, Any] = {}
    models: list[str] = []
    subagents = 0

    def note_model(model: Any) -> None:
        name = model.get("name") if isinstance(model, dict) else None
        if isinstance(name, str) and name and name not in models:
            models.append(name)

    for _, record in _json_objects(text):
        body = record.get(str(record.get("type")))
        if not isinstance(body, dict):
            continue
        if record.get("type") == "trajectory":
            session_id = session_id or record.get("session_id")
            agent = body.get("agent") if isinstance(body.get("agent"), dict) else {}
            note_model(agent.get("model"))
            if body.get("parent_trajectory_id"):
                subagents += 1
            elif isinstance(agent.get("model"), dict) and not root_model:
                root_model = agent["model"]
        elif record.get("type") == "step":
            note_model(body.get("model"))
    if not isinstance(session_id, str):
        return {}
    summary: dict[str, Any] = {"session_id": session_id, "models": models, "subagents": subagents}
    for key in ("provider", "reasoning_effort"):
        if isinstance(root_model.get(key), str):
            summary[key] = root_model[key]
    return summary


def record_trajectory(
    run_dir: Path,
    *,
    agent: dict[str, Any] | None,
    raw_output: str,
    succeeded: bool,
    timed_out: bool,
    requested_effort: str | None = None,
    requested_model: str | None = None,
) -> list[str]:
    """Write `trajectory.atif.jsonl` into the trial directory and return any warnings.

    `raw_output` is what the agent program printed, before sift reduces it to the final
    answer. A file the runner wrote itself is validated and otherwise left alone. Nothing
    happens without the `trajectory` extra, or for a program the package cannot convert.
    """
    if not trajectory_available():
        return []
    target = run_dir / TRAJECTORY_FILE
    program = (agent or {}).get("program")
    written_here = False
    # The trial has already run and must be saved whatever happens here, including an
    # `atif` that fails to import or is an older major version under the same name.
    try:
        import atif

        if not target.exists():
            if program not in _CONVERTED_PROGRAMS or not raw_output.strip():
                return []
            written_here = True
            version = (agent or {}).get("version")
            written = _convert(
                target,
                program=program,
                raw_output=raw_output,
                agent_version=version if isinstance(version, str) else None,
                requested_effort=requested_effort,
                requested_model=requested_model,
                succeeded=succeeded,
                timed_out=timed_out,
            )
            if not written:
                return [f"trajectory: no steps found in the {program} output"]
        return [
            f"trajectory: {finding.rule_id}: {finding.message}"
            for finding in atif.validate(target)
        ]
    except Exception as exc:  # noqa: BLE001
        if not written_here:
            return [f"trajectory: could not be validated: {type(exc).__name__}: {exc}"]
        try:
            target.unlink(missing_ok=True)
        except OSError:
            pass
        return [f"trajectory: not recorded: {type(exc).__name__}: {exc}"]
