"""Turn `opencode run --format json` output into ATIF events.

The `atif` package has no adapter for opencode. The events built here have the layout its
own adapters produce, so `trajectory_file` handles them the same way from there on.

opencode prints one finished part per line: `step_start`, `text`, `reasoning`, `tool_use`
and `step_finish`, each with the part under `part`. It prints neither the prompt nor the
model's name, and only the parts of the session it started, so a subagent's steps are not
in the output. Written against opencode 1.18.33.
"""

from __future__ import annotations

from typing import Any

from sift_eval.trajectory_pi import _iso


def _metrics(part: dict[str, Any]) -> dict[str, Any]:
    tokens = part.get("tokens")
    if not isinstance(tokens, dict):
        return {}
    cache = tokens.get("cache") if isinstance(tokens.get("cache"), dict) else {}

    def amount(source: dict[str, Any], key: str) -> int:
        value = source.get(key)
        return int(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else 0

    # ATIF counts cached tokens inside input_tokens; opencode reports the three apart.
    cache_read, cache_write = amount(cache, "read"), amount(cache, "write")
    metrics: dict[str, Any] = {
        "input_tokens": amount(tokens, "input") + cache_read + cache_write,
        "output_tokens": amount(tokens, "output"),
        "cache_read_tokens": cache_read,
        "cache_write_tokens": cache_write,
        "reasoning_tokens": amount(tokens, "reasoning"),
    }
    cost = part.get("cost")
    if isinstance(cost, (int, float)) and not isinstance(cost, bool) and cost >= 0:
        metrics["cost_usd"] = float(cost)
    return metrics


def _action_and_result(part: dict[str, Any], when: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """A tool part as the call the step made and the result that came back.

    opencode prints a tool part only once it has finished, so both halves come from it.
    """
    state = part.get("state") if isinstance(part.get("state"), dict) else {}
    times = state.get("time") if isinstance(state.get("time"), dict) else {}
    call_id = str(part["callID"])
    arguments = state.get("input")
    failed = state.get("status") == "error"
    output = state.get("error") if failed else state.get("output")
    action = {
        "action_id": call_id,
        "type": "tool",
        "name": str(part.get("tool") or ""),
        "arguments": arguments if isinstance(arguments, dict) else {},
        "start_time": _iso(times.get("start")) or when,
    }
    result = {
        "action_id": call_id,
        "errored": failed,
        "end_time": _iso(times.get("end")) or when,
        "output": [{"text": output}] if isinstance(output, str) and output else [],
    }
    return action, result


def opencode_events(objects: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """ATIF events for the JSON objects opencode printed, in order. Empty when it took no step.

    A model call is everything between `step_start` and `step_finish`. A run cut off at its
    timeout keeps the parts of the call it was in, without that call's token counts.
    """
    session_id = next(
        (obj["sessionID"] for obj in objects if isinstance(obj.get("sessionID"), str)), None
    )
    if not session_id:
        return []
    events: list[dict[str, Any]] = []
    last_time = "1970-01-01T00:00:00Z"

    def add(payload: dict[str, Any], when: str) -> None:
        events.append(
            {
                "type": "event",
                "session_id": session_id,
                "trajectory_id": session_id,
                "event": {
                    "event_id": f"opencode-{len(events) + 1}",
                    "timestamp": when,
                    **payload,
                },
            }
        )

    step: dict[str, Any] | None = None
    results: list[dict[str, Any]] = []
    saw_step = False

    def close_step(metrics: dict[str, Any]) -> None:
        nonlocal step, results, saw_step
        if step is not None and step["content"]:
            saw_step = True
            step["end_time"] = last_time
            if metrics:
                step["metrics"] = metrics
            add({"step": {key: value for key, value in step.items() if value}}, step["start_time"])
            for result in results:
                add({"action": result}, result["end_time"])
        step, results = None, []

    for obj in objects:
        part = obj.get("part")
        if not isinstance(part, dict):
            continue
        last_time = _iso(obj.get("timestamp")) or last_time
        if not events:
            add({"trajectory": {"agent": {"name": "opencode"}}}, last_time)
        kind = obj.get("type")
        if kind == "step_finish":
            close_step(_metrics(part))
            continue
        if kind == "step_start":
            close_step({})
        if step is None:
            step = {"source": "agent", "start_time": last_time, "content": [], "actions": []}
        if kind in ("text", "reasoning") and part.get("text"):
            text = str(part["text"])
            step["content"].append({"text": text} if kind == "text" else {"reasoning": {"text": text}})
        elif kind == "tool_use" and part.get("callID"):
            action, result = _action_and_result(part, last_time)
            step["content"].append({"action_id": action["action_id"]})
            step["actions"].append(action)
            results.append(result)
    close_step({})
    return events if saw_step else []
