"""What a trace says about one step: when it happened, how long it ran, how it ended.

The excerpts are written in the shape each agent program prints. A fact the program did
not print must be missing from the event, never 0 and never worked out from nothing.
"""

from __future__ import annotations

import json

from sift_eval.adapters.trace_parsers import parse_agent_output


def _events(parser: str, *rows: dict, kind: str) -> dict[str, dict]:
    """The events of one type, by call id."""
    raw = "\n".join(json.dumps(row) for row in rows)
    _, events, _, _ = parse_agent_output(parser, raw)
    return {event.get("id", ""): event for event in events if event["type"] == kind}


def _facts(event: dict) -> dict:
    return {key: event[key] for key in ("at", "ms", "exit_code", "is_error") if key in event}


def test_claude_reports_event_times_and_the_exit_code_of_a_failed_command():
    def call(cid: str, name: str) -> dict:
        block = {"type": "tool_use", "id": cid, "name": name, "input": {}}
        return {
            "type": "assistant",
            "timestamp": "2026-01-01T10:00:00.500Z",
            "message": {"id": "m1", "content": [block]},
        }

    def result(cid: str, content: str, *, failed: bool, **row: str) -> dict:
        block = {"type": "tool_result", "tool_use_id": cid, "content": content, "is_error": failed}
        return {"type": "user", "message": {"content": [block]}, **row}

    rows = (
        call("failed", "Bash"),
        result("failed", "Exit code 2\nboom", failed=True, timestamp="2026-01-01T10:00:03Z"),
        call("refused", "Bash"),
        result("refused", "This command is not allowed.", failed=True),
        call("passed", "Bash"),
        result("passed", "Exit code 3\nis only text it printed", failed=False),
        call("read", "Read"),
        result("read", "Exit code 1\n", failed=True),
    )

    results = _events("claude", *rows, kind="tool_result")

    assert _facts(results["failed"]) == {
        "at": "2026-01-01T10:00:03.000Z",
        "exit_code": 2,
        "is_error": True,
    }
    assert _facts(results["refused"]) == {"is_error": True}
    assert _facts(results["passed"]) == {"is_error": False}
    assert _facts(results["read"]) == {"is_error": True}
    assert _events("claude", *rows, kind="tool_call")["failed"]["at"] == "2026-01-01T10:00:00.500Z"


def test_codex_reports_exit_codes_and_no_times():
    command = {"id": "c1", "type": "command_execution", "command": "false"}
    change = {"id": "f1", "type": "file_change", "changes": [], "status": "completed"}

    results = _events(
        "codex",
        {"type": "item.completed", "item": {**command, "exit_code": 1, "status": "failed"}},
        {"type": "item.completed", "item": change},
        kind="tool_result",
    )

    assert _facts(results["c1"]) == {"exit_code": 1, "is_error": True}
    assert _facts(results["f1"]) == {"is_error": False}


def test_pi_reports_how_long_a_call_ran_and_when_its_result_came():
    calls = [{"type": "toolCall", "id": cid, "name": "bash", "arguments": {}} for cid in ("a", "b")]
    reply = {"role": "assistant", "content": calls, "timestamp": 1767261600000, "durationMs": 1500}

    def result(cid: str, **message: object) -> dict:
        body = {"role": "toolResult", "toolCallId": cid, "toolName": "bash", **message}
        return {"type": "message_end", "message": body}

    end = {
        "type": "tool_execution_end",
        "toolCallId": "a",
        "result": {"structuredContent": {"exit_code": 127, "wall_time_seconds": 0}},
    }
    rows = (
        {"type": "message_end", "message": reply},
        end,
        result("a", isError=True, durationMs=28, timestamp=1767261602000),
        result("b", isError=True),
    )

    results = _events("pi", *rows, kind="tool_result")

    assert _facts(results["a"]) == {
        "at": "2026-01-01T10:00:02.000Z",
        "ms": 28,
        "exit_code": 127,
        "is_error": True,
    }
    assert _facts(results["b"]) == {"is_error": True}
    # The reply's timestamp is its start, so the call it asked for is as old as its end.
    assert _events("pi", *rows, kind="tool_call")["a"]["at"] == "2026-01-01T10:00:01.500Z"


def test_opencode_reports_start_duration_and_exit_code_apart_from_its_own_verdict():
    def use(cid: str, tool: str, **state: object) -> dict:
        return {"type": "tool_use", "part": {"tool": tool, "callID": cid, "state": state}}

    times = {"start": 1767261600000, "end": 1767261600250}
    rows = (
        use("nonzero", "bash", status="completed", metadata={"exit": 1}, time=times),
        use("killed", "bash", status="completed", metadata={"exit": None}),
        use("edit", "edit", status="error", error="no match", time=times),
    )

    results = _events("opencode", *rows, kind="tool_result")

    assert _facts(results["nonzero"]) == {
        "at": "2026-01-01T10:00:00.250Z",
        "ms": 250,
        "exit_code": 1,
        "is_error": False,
    }
    assert _facts(results["killed"]) == {"is_error": False}
    assert _facts(results["edit"]) == {
        "at": "2026-01-01T10:00:00.250Z",
        "ms": 250,
        "is_error": True,
    }
    assert _events("opencode", *rows, kind="tool_call")["nonzero"]["at"] == (
        "2026-01-01T10:00:00.000Z"
    )
