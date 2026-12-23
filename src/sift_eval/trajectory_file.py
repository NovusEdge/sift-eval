"""Write a trial's steps as an ATIF 2.0 trajectory file.

ATIF is the Agent Trajectory Interchange Format (https://github.com/harbor-framework/atif).
The `atif` package does the conversion from each agent program's own log, and is only
present when sift was installed with the `trajectory` extra. Without it no file is written.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from typing import Any

TRAJECTORY_FILE = "trajectory.atif.jsonl"

# Agent programs the atif package converts itself, by the name of its adapter.
_ADAPTER_FORMATS = {"claude": "claude-code", "codex": "codex"}


def trajectory_available() -> bool:
    """Whether the `trajectory` extra is installed."""
    return all(importlib.util.find_spec(name) is not None for name in ("atif", "pydantic"))


def _json_objects(raw_output: str) -> list[tuple[bytes, dict[str, Any]]]:
    objects = []
    for line in raw_output.splitlines():
        try:
            parsed = json.loads(line)
        except ValueError:
            continue
        if isinstance(parsed, dict):
            objects.append((line.encode("utf-8"), parsed))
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


def _claude_init(objects: list[tuple[bytes, dict[str, Any]]]) -> tuple[bytes, dict[str, Any]] | None:
    for line, obj in objects:
        if obj.get("type") == "system" and obj.get("subtype") == "init":
            return line, obj
    return None


def _claude_loaded(objects: list[tuple[bytes, dict[str, Any]]]) -> dict[str, Any]:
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


def _claude_reported_cost(objects: list[tuple[bytes, dict[str, Any]]]) -> float | None:
    results = [obj for _, obj in objects if obj.get("type") == "result"]
    cost = results[-1].get("total_cost_usd") if results else None
    return float(cost) if isinstance(cost, (int, float)) else None


def _claude_events(objects: list[tuple[bytes, dict[str, Any]]], status: str) -> list[dict[str, Any]]:
    """Events for a Claude Code stream, with each subagent as a trajectory of its own.

    The adapter puts a subagent's steps into its parent's trajectory. Claude Code marks them
    with `parent_tool_use_id`, the id of the Agent call that started the subagent, so they
    are converted apart from the parent's lines and linked back to that call.
    """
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
    # The init line names the model, which the adapter needs to label a subagent's steps.
    init = _claude_init(objects)
    init_lines = [init[0]] if init else []
    for parent_call, lines in subagent_lines.items():
        child = list(
            adapters.iter_events_bytes(b"\n".join(init_lines + lines), from_format="claude-code")
        )
        if not child:
            continue
        child_id = f"{session_id}#{parent_call}"
        for event in child:
            event["trajectory_id"] = child_id
            event["event"]["event_id"] = f"{parent_call}:{event['event']['event_id']}"
        lineage = {
            "parent_trajectory_id": session_id,
            "parent_reason": "subagent",
            "parent_action_id": parent_call,
            "status": status,
        }
        first_timestamp = child[0]["event"]["timestamp"]
        events.append(_patch_event(session_id, child_id, "lineage", first_timestamp, lineage))
        events.extend(child)
    return events


def _set_session_cost(records: list[dict[str, Any]], cost_usd: float) -> None:
    """Record the cost the program reported for the whole session.

    A patch event cannot carry it: a patch replaces `final_metrics`, which would drop the
    token totals the package computes. The manifest in the first record repeats each
    session's summary, so both copies are set.
    """
    cost = {"total_cost_usd": cost_usd, "cost_source": "reported"}
    for record in records:
        if record.get("type") == "session":
            record["session"].setdefault("final_metrics", {}).update(cost)
        if record.get("type") == "meta":
            for session in record["meta"].get("manifest", {}).get("sessions", []):
                session["session"].setdefault("final_metrics", {}).update(cost)


def _convert(
    target: Path,
    *,
    program: str,
    raw_output: str,
    agent_version: str | None,
    succeeded: bool,
    timed_out: bool,
) -> bool:
    """Write the trajectory file from the program's printed output. False if it has no step."""
    import atif
    from atif import adapters

    status = "completed" if succeeded else ("cancelled" if timed_out else "failed")
    reported_cost = None
    agent_patch: dict[str, Any] = {"version": agent_version} if agent_version else {}
    if program == "claude":
        objects = _json_objects(raw_output)
        events = _claude_events(objects, status)
        reported_cost = _claude_reported_cost(objects)
        agent_patch.update(_claude_loaded(objects))
    else:
        events = list(
            adapters.iter_events_bytes(
                raw_output.encode("utf-8"), from_format=_ADAPTER_FORMATS[program]
            )
        )
    if not events:
        return False

    session_id = events[0]["session_id"]
    root_patch: dict[str, Any] = {"status": status}
    if agent_patch:
        root_patch["agent"] = agent_patch
    last_timestamp = events[-1]["event"]["timestamp"]
    events.append(_patch_event(session_id, session_id, "summary", last_timestamp, root_patch))
    for seq, event in enumerate(events, start=1):
        event["event"]["seq"] = seq

    meta = {"type": "meta", "meta": {"schema_version": "ATIF-v2.0", "document_type": "events"}}
    # The package consolidates an events document it has loaded, so the events go through
    # a file of their own first.
    events_file = target.with_name("trajectory.atif-e.jsonl")
    try:
        atif.write_raw_records([meta, *events], events_file)
        atif.dump(atif.hydrate(atif.consolidate(atif.load(events_file))), target)
    finally:
        events_file.unlink(missing_ok=True)
    if reported_cost is not None:
        records = list(atif.iter_raw_records(target))
        _set_session_cost(records, reported_cost)
        atif.write_raw_records(records, target)
    return True


def record_trajectory(
    run_dir: Path,
    *,
    agent: dict[str, Any] | None,
    raw_output: str,
    succeeded: bool,
    timed_out: bool,
) -> list[str]:
    """Write `trajectory.atif.jsonl` into the trial directory and return any warnings.

    `raw_output` is what the agent program printed, before sift reduces it to the final
    answer. A file the runner wrote itself is validated and otherwise left alone. Nothing
    happens without the `trajectory` extra, or for a program the package cannot convert.
    """
    if not trajectory_available():
        return []
    import atif

    target = run_dir / TRAJECTORY_FILE
    program = (agent or {}).get("program")
    try:
        if not target.is_file():
            if program not in _ADAPTER_FORMATS or not raw_output.strip():
                return []
            version = (agent or {}).get("version")
            written = _convert(
                target,
                program=program,
                raw_output=raw_output,
                agent_version=version if isinstance(version, str) else None,
                succeeded=succeeded,
                timed_out=timed_out,
            )
            if not written:
                return [f"trajectory: no steps found in the {program} output"]
        return [
            f"trajectory: {finding.rule_id}: {finding.message}"
            for finding in atif.validate(target)
        ]
    # The trial is already run and must be saved whatever the conversion does. ValueError
    # covers pydantic's ValidationError; the lookups cover an event the adapter left short.
    except (atif.AtifError, ValueError, LookupError, TypeError, OSError) as exc:
        target.unlink(missing_ok=True)
        return [f"trajectory: not recorded: {exc}"]
