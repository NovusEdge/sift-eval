"""Turn pi's `--mode json` output into ATIF events.

The `atif` package has no adapter for pi. The events built here have the layout its own
adapters produce, so `trajectory_file` handles them the same way from there on.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

_EPOCH = "1970-01-01T00:00:00Z"


def _iso(timestamp: Any) -> str | None:
    """pi stamps a message in milliseconds since the epoch, and its session line in ISO."""
    if isinstance(timestamp, str) and timestamp:
        return timestamp
    if isinstance(timestamp, bool) or not isinstance(timestamp, (int, float)):
        return None
    try:
        moment = datetime.fromtimestamp(timestamp / 1000, UTC)
    except (OverflowError, OSError, ValueError):
        return None
    return moment.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _text_parts(content: Any) -> list[dict[str, Any]]:
    if isinstance(content, str):
        return [{"text": content}] if content else []
    parts = []
    for part in content if isinstance(content, list) else []:
        if isinstance(part, dict) and part.get("type") == "text" and part.get("text"):
            parts.append({"text": str(part["text"])})
    return parts


def _metrics(usage: Any) -> dict[str, Any]:
    if not isinstance(usage, dict):
        return {}

    def amount(key: str) -> int:
        value = usage.get(key)
        return value if isinstance(value, int) and not isinstance(value, bool) else 0

    # ATIF counts cached tokens inside input_tokens; pi reports the three apart.
    metrics: dict[str, Any] = {
        "input_tokens": amount("input") + amount("cacheRead") + amount("cacheWrite"),
        "output_tokens": amount("output"),
        "cache_read_tokens": amount("cacheRead"),
        "cache_write_tokens": amount("cacheWrite"),
        "reasoning_tokens": amount("reasoning"),
    }
    cost = usage.get("cost")
    total = cost.get("total") if isinstance(cost, dict) else None
    if isinstance(total, (int, float)) and not isinstance(total, bool) and total >= 0:
        metrics["cost_usd"] = float(total)
    return metrics


def _model(message: dict[str, Any]) -> dict[str, Any]:
    model = {
        "name": message.get("model"),
        "provider": message.get("provider"),
        "reasoning_effort": message.get("thinkingLevel"),
    }
    return {key: value for key, value in model.items() if isinstance(value, str) and value}


def _agent_step(message: dict[str, Any], when: str) -> dict[str, Any]:
    content: list[dict[str, Any]] = []
    actions: list[dict[str, Any]] = []
    parts = message.get("content")
    for part in parts if isinstance(parts, list) else []:
        if not isinstance(part, dict):
            continue
        kind = part.get("type")
        if kind == "text" and part.get("text"):
            content.append({"text": str(part["text"])})
        elif kind == "thinking" and part.get("thinking"):
            content.append({"reasoning": {"text": str(part["thinking"])}})
        elif kind == "toolCall" and part.get("id"):
            call_id = str(part["id"])
            arguments = part.get("arguments")
            content.append({"action_id": call_id})
            actions.append(
                {
                    "action_id": call_id,
                    "type": "tool",
                    "name": str(part.get("name") or ""),
                    "arguments": arguments if isinstance(arguments, dict) else {},
                    "start_time": when,
                }
            )
    step: dict[str, Any] = {"source": "agent", "start_time": when, "end_time": when}
    optional = {
        "model": _model(message),
        "content": content,
        "actions": actions,
        "metrics": _metrics(message.get("usage")),
    }
    step.update({key: value for key, value in optional.items() if value})
    return step


def pi_events(objects: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """ATIF events for the JSON objects pi printed, in order. Empty when no session began.

    Only finished messages are read (`message_end`), so a run cut off at its timeout keeps
    every message that completed before the cut.
    """
    session = next((obj for obj in objects if obj.get("type") == "session"), None)
    session_id = session.get("id") if session else None
    if not isinstance(session_id, str) or not session_id:
        return []
    last_time = _iso(session.get("timestamp")) or _EPOCH
    events: list[dict[str, Any]] = []

    def add(payload: dict[str, Any], when: str | None) -> None:
        nonlocal last_time
        last_time = when or last_time
        events.append(
            {
                "type": "event",
                "session_id": session_id,
                "trajectory_id": session_id,
                "event": {"event_id": f"pi-{len(events) + 1}", "timestamp": last_time, **payload},
            }
        )

    agent: dict[str, Any] = {"name": "pi"}
    trajectory: dict[str, Any] = {"agent": agent}
    if isinstance(session.get("cwd"), str):
        trajectory["environments"] = [{"cwd": session["cwd"]}]
    add({"trajectory": trajectory}, last_time)

    saw_step = False
    for obj in objects:
        message = obj.get("message")
        if obj.get("type") != "message_end" or not isinstance(message, dict):
            continue
        when = _iso(message.get("timestamp")) or last_time
        role = message.get("role")
        if role == "system":
            tools = message.get("toolsAdded")
            names = [
                tool["name"]
                for tool in (tools if isinstance(tools, list) else [])
                if isinstance(tool, dict) and isinstance(tool.get("name"), str)
            ]
            if names:
                add({"trajectory": {"agent": {"tools": [{"name": name} for name in names]}}}, when)
        elif role == "user":
            content = _text_parts(message.get("content"))
            if content:
                add({"step": {"source": "user", "content": content}}, when)
                saw_step = True
        elif role == "assistant":
            if "model" not in agent and _model(message):
                agent["model"] = _model(message)
                add({"trajectory": {"agent": {"model": agent["model"]}}}, when)
            payload: dict[str, Any] = {"step": _agent_step(message, when)}
            if isinstance(message.get("responseId"), str):
                payload["response_id"] = message["responseId"]
            add(payload, when)
            saw_step = True
        elif role == "toolResult" and message.get("toolCallId"):
            action = {
                "action_id": str(message["toolCallId"]),
                "errored": bool(message.get("isError")),
                "end_time": when,
                "output": _text_parts(message.get("content")),
            }
            add({"action": action}, when)
    return events if saw_step else []
