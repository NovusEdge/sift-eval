import json
from dataclasses import dataclass
from pathlib import Path

from sift_eval.adapters.pydantic_ai import from_pydantic_result
from sift_eval.adapters.trace_parsers import parse_agent_output, reported_model


@dataclass
class _Part:
    part_kind: str
    content: object = None
    tool_name: str = ""
    args: object = None
    tool_call_id: str = ""


@dataclass
class _Msg:
    kind: str
    parts: list[_Part]


@dataclass
class _Usage:
    input_tokens: int = 120
    output_tokens: int = 40


class _FakePydanticResult:
    output = "Refund issued."

    def all_messages(self):
        return [
            _Msg("request", [_Part("user-prompt", content="Refund A1")]),
            _Msg(
                "response",
                [
                    _Part(
                        "tool-call",
                        tool_name="lookup_order",
                        args='{"id": "A1"}',
                        tool_call_id="c1",
                    )
                ],
            ),
            _Msg(
                "request",
                [
                    _Part(
                        "tool-return",
                        tool_name="lookup_order",
                        content={"status": "paid"},
                        tool_call_id="c1",
                    )
                ],
            ),
            _Msg("response", [_Part("text", content="Refund issued.")]),
        ]

    def usage(self):
        return _Usage()


def test_from_pydantic_result():
    out = from_pydantic_result(_FakePydanticResult())
    assert out.output == "Refund issued."
    assert out.usage == {"input_tokens": 120, "output_tokens": 40}
    kinds = [e["type"] for e in out.trace]
    assert "tool_call" in kinds and "tool_result" in kinds
    tc = next(e for e in out.trace if e["type"] == "tool_call")
    assert tc["name"] == "lookup_order"
    assert tc["args"] == {"id": "A1"}


def test_trace_parsers_and_fallback():
    claude_jsonl = "\n".join(
        [
            json.dumps(
                {
                    "type": "assistant",
                    "message": {
                        "content": [
                            {"type": "tool_use", "id": "t1", "name": "Bash", "input": {"cmd": "ls"}},
                            {"type": "text", "text": "All fixed."},
                        ]
                    },
                }
            ),
            json.dumps(
                {
                    "type": "result",
                    "result": "All fixed.",
                    "total_cost_usd": 0.05,
                    "usage": {"input_tokens": 50, "output_tokens": 10},
                }
            ),
        ]
    )
    text, events, usage, warnings = parse_agent_output("claude", claude_jsonl)
    assert text == "All fixed."
    assert any(e["type"] == "tool_call" and e["name"] == "Bash" for e in events)
    assert usage is not None and usage["cost_usd"] == 0.05
    assert warnings == []

    # Codex JSONL (including item.started which should not duplicate item.completed)
    codex_jsonl = "\n".join(
        [
            json.dumps(
                {
                    "type": "item.started",
                    "item": {
                        "id": "cmd1",
                        "type": "command_execution",
                        "command": "pytest",
                        "aggregated_output": "",
                    },
                }
            ),
            json.dumps(
                {
                    "type": "item.completed",
                    "item": {
                        "id": "cmd1",
                        "type": "command_execution",
                        "command": "pytest",
                        "aggregated_output": "1 passed",
                        "exit_code": 0,
                    },
                }
            ),
            json.dumps(
                {
                    "type": "item.completed",
                    "item": {"type": "agent_message", "text": "Codex done."},
                }
            ),
            json.dumps(
                {
                    "type": "turn.completed",
                    "usage": {"input_tokens": 30, "output_tokens": 15},
                }
            ),
        ]
    )
    c_text, c_events, c_usage, c_warnings = parse_agent_output("codex", codex_jsonl)
    assert c_text == "Codex done."
    codex_calls = [e for e in c_events if e["type"] == "tool_call" and e["args"] == {"command": "pytest"}]
    assert len(codex_calls) == 1
    assert any(e["type"] == "tool_result" and e["is_error"] is False for e in c_events)
    assert c_usage == {"input_tokens": 30, "output_tokens": 15}
    assert c_warnings == []

    # Pi JSONL
    pi_jsonl = "\n".join(
        [
            json.dumps(
                {
                    "type": "message_end",
                    "message": {
                        "role": "assistant",
                        "content": [
                            {"type": "toolCall", "id": "p1", "name": "read", "arguments": {"path": "a.py"}},
                            {"type": "text", "text": "Pi done."},
                        ],
                        "usage": {"input": 20, "output": 5, "cost": {"total": 0.01}},
                    },
                }
            ),
            json.dumps(
                {
                    "type": "message_end",
                    "message": {
                        "role": "toolResult",
                        "toolCallId": "p1",
                        "toolName": "read",
                        "content": "print(1)",
                        "isError": False,
                    },
                }
            ),
        ]
    )
    p_text, p_events, p_usage, p_warnings = parse_agent_output("pi", pi_jsonl)
    assert p_text == "Pi done."
    assert any(e["type"] == "tool_call" and e["name"] == "read" for e in p_events)
    assert any(e["type"] == "tool_result" and e["name"] == "read" for e in p_events)
    assert p_usage == {"input_tokens": 20, "output_tokens": 5, "cost_usd": 0.01}
    assert p_warnings == []

    # Soft fallback on non-JSON output
    text2, events2, usage2, warnings2 = parse_agent_output("pi", "plain text reply")
    assert text2 == "plain text reply"
    assert events2 == []
    assert usage2 is None
    assert len(warnings2) == 1


def test_trace_parsers_survive_bad_shapes():
    claude_bad = "\n".join(
        [
            json.dumps({"type": "assistant", "message": "not-a-dict"}),
            json.dumps(
                {
                    "type": "assistant",
                    "message": {
                        "content": ["not-a-dict", 42, {"type": "text", "text": "Claude ok."}]
                    },
                }
            ),
            json.dumps({"type": "user", "message": ["not-a-dict"]}),
            json.dumps({"type": "user", "message": {"content": ["bad-block"]}}),
            json.dumps({"type": "result", "total_cost_usd": "bad", "usage": "bad-usage"}),
            json.dumps(
                {
                    "type": "result",
                    "total_cost_usd": True,
                    "usage": {"input_tokens": "abc", "output_tokens": True},
                }
            ),
        ]
    )
    c_text, c_events, c_usage, c_warnings = parse_agent_output("claude", claude_bad)
    assert c_text == "Claude ok."
    assert len(c_events) == 1
    assert c_usage is None
    assert c_warnings == []

    # Item shapes as codex-cli 0.179.0 defines them (codex-rs/exec/src/exec_events.rs).
    codex_items = [
        {"id": "item_1", "type": "tool_call", "tool": "apply_patch"},
        {"id": "item_2", "type": "reasoning", "text": "thinking"},
        {
            "id": "item_3",
            "type": "mcp_tool_call",
            "server": "linear",
            "tool": "list_issues",
            "arguments": {"team": "ENG"},
            "result": None,
            "error": {"message": "not signed in"},
            "status": "failed",
        },
        {
            "id": "item_4",
            "type": "file_change",
            "changes": [{"path": "src/app.py", "kind": "update"}],
            "status": "completed",
        },
        {"id": "item_5", "type": "a_type_added_later", "target": "x"},
    ]
    done = [json.dumps({"type": "item.completed", "item": item}) for item in codex_items]
    updated = json.dumps({"type": "item.updated", "item": codex_items[2]})
    _, item_events, _, _ = parse_agent_output("codex", "\n".join([updated, *done]))
    assert [(e["name"], e["args"]) for e in item_events if e["type"] == "tool_call"] == [
        ("apply_patch", {}),
        ("mcp__linear__list_issues", {"team": "ENG"}),
        ("file_change", {"changes": [{"path": "src/app.py", "kind": "update"}], "status": "completed"}),
    ]
    # A type the parser has no case for is kept whole, and is not a tool call.
    assert [e["item"] for e in item_events if e["type"] == "unknown_item"] == [codex_items[4]]
    # Every finished call has a result, so a call without one is a call that was cut off.
    assert [(e["name"], e["is_error"]) for e in item_events if e["type"] == "tool_result"] == [
        ("apply_patch", False),
        ("mcp__linear__list_issues", True),
        ("file_change", False),
    ]

    codex_bad = "\n".join(
        [
            json.dumps({"type": "item.completed", "item": "not-a-dict"}),
            json.dumps({"type": "turn.completed", "usage": ["not-a-dict"]}),
            json.dumps(
                {
                    "type": "turn.completed",
                    "usage": {"input_tokens": "bad", "output_tokens": True},
                }
            ),
        ]
    )
    x_text, x_events, x_usage, x_warnings = parse_agent_output("codex", codex_bad)
    assert x_text == codex_bad
    assert x_events == []
    assert x_usage is None
    assert x_warnings == []

    pi_bad = "\n".join(
        [
            json.dumps({"type": "message_end", "message": "not-a-dict"}),
            json.dumps(
                {
                    "type": "message_end",
                    "message": {
                        "role": "assistant",
                        "content": ["bad-block", {"type": "text", "text": "Pi ok."}],
                        "usage": "not-a-dict",
                    },
                }
            ),
            json.dumps(
                {
                    "type": "message_end",
                    "message": {
                        "role": "assistant",
                        "content": [],
                        "usage": {"input": "bad", "output": True, "cost": {"total": "nope"}},
                    },
                }
            ),
            json.dumps(
                {
                    "type": "message_end",
                    "message": {
                        "role": "assistant",
                        "content": [],
                        "usage": {"input": 7, "output": 3, "cost": "bad"},
                    },
                }
            ),
        ]
    )
    p_text, p_events, p_usage, p_warnings = parse_agent_output("pi", pi_bad)
    assert p_text == "Pi ok."
    assert any(e["type"] == "message" and e["content"] == "Pi ok." for e in p_events)
    assert p_usage == {"input_tokens": 7, "output_tokens": 3}
    assert p_warnings == []


def test_reported_model_uses_first_reply():
    # Shapes copied from real output of claude 2.1.355, pi 1.10.0 and codex-cli 0.179.0.
    claude = "\n".join(
        json.dumps(row)
        for row in [
            {"type": "system", "subtype": "init", "model": "model-a"},
            {"type": "assistant", "message": {"model": "model-a", "content": []}},
            {"type": "assistant", "message": {"model": "model-b", "content": []}},
        ]
    )
    pi = "\n".join(
        json.dumps(row)
        for row in [
            {"type": "message_end", "message": {"role": "user", "content": []}},
            {"type": "message_end", "message": {"role": "assistant", "model": "model-c", "provider": "p"}},
        ]
    )
    codex = json.dumps({"type": "turn.completed", "usage": {"input_tokens": 1, "output_tokens": 1}})

    assert reported_model("claude", claude) == "model-a"
    assert reported_model("pi", pi) == "model-c"
    assert reported_model("codex", codex) is None
    assert reported_model("claude", "not json at all") is None


# The opencode fixtures are real output of opencode 1.18.33, run against a stand-in provider.
OPENCODE_FIXTURES = Path(__file__).parent / "fixtures"


def test_input_tokens_count_cached_input_for_every_program():
    # Usage as claude 2.1.355 and codex-cli 0.179.0 printed it for a one-line question.
    # Claude Code leaves cached input out of input_tokens and Codex counts it in.
    claude = json.dumps(
        {
            "type": "result",
            "result": "plover",
            "total_cost_usd": 0.00491527,
            "usage": {
                "input_tokens": 6,
                "cache_creation_input_tokens": 20377,
                "cache_read_input_tokens": 67677,
                "output_tokens": 325,
            },
        }
    )
    codex = json.dumps(
        {
            "type": "turn.completed",
            "usage": {
                "input_tokens": 17963,
                "cached_input_tokens": 10112,
                "cache_write_input_tokens": 0,
                "output_tokens": 490,
                "reasoning_output_tokens": 122,
            },
        }
    )

    assert parse_agent_output("claude", claude)[2] == {
        "input_tokens": 88060,
        "output_tokens": 325,
        "cache_read_tokens": 67677,
        "cache_write_tokens": 20377,
        "cost_usd": 0.00491527,
    }
    assert parse_agent_output("codex", codex)[2] == {
        "input_tokens": 17963,
        "output_tokens": 490,
        "cache_read_tokens": 10112,
        "cache_write_tokens": 0,
    }
    # A program that prints no cache figures gets none, which differs from a cache of zero.
    plain = json.dumps({"type": "turn.completed", "usage": {"input_tokens": 30, "output_tokens": 5}})
    assert parse_agent_output("codex", plain)[2] == {"input_tokens": 30, "output_tokens": 5}


def test_opencode_output_becomes_trace_events():
    raw = (OPENCODE_FIXTURES / "opencode_stream.jsonl").read_text(encoding="utf-8")

    text, events, usage, warnings = parse_agent_output("opencode", raw)

    # The answer holds U+2028, which opencode prints raw and which must not cut the line.
    assert (text, warnings) == ("all\u2028done", [])
    # Two model calls of 60 new and 40 cached input, 20 output and 50 reasoning tokens:
    # cached input is input, and reasoning is output.
    assert usage == {
        "input_tokens": 200,
        "output_tokens": 140,
        "cache_read_tokens": 80,
        "cache_write_tokens": 0,
        "cost_usd": 0.0,
    }
    (call,) = [e for e in events if e["type"] == "tool_call"]
    (result,) = [e for e in events if e["type"] == "tool_result"]
    assert (call["name"], call["args"]["command"]) == ("bash", "echo rate-limit; echo hi")
    assert (result["output"], result["is_error"]) == ("rate-limit\nhi\n", False)
    answers = [e for e in events if e["type"] == "message"]
    assert (call["turn"], answers[-1]["turn"]) == (1, 2)


def test_opencode_s_own_prompt_after_compaction_is_not_the_agents_answer():
    lines = (OPENCODE_FIXTURES / "opencode_compaction.jsonl").read_text("utf-8").split("\n")
    # Cut off right after opencode's "Continue if you have next steps" part.
    text, _, _, _ = parse_agent_output("opencode", "\n".join(lines[:7]))

    assert not text.startswith("Continue")


def test_a_tool_call_opencode_rejected_is_an_error_result():
    raw = (OPENCODE_FIXTURES / "opencode_rejected.jsonl").read_text(encoding="utf-8")

    _, events, _, _ = parse_agent_output("opencode", raw)

    (result,) = [e for e in events if e["type"] == "tool_result"]
    assert result["is_error"] is True
    assert "rejected permission" in result["output"]


def test_from_pydantic_result_carries_cache_counts():
    """Cached prompt tokens must reach usage, or they bill at the full input rate (#153)."""

    class _CachedUsage:
        input_tokens = 120
        output_tokens = 40
        cache_read_tokens = 100
        cache_write_tokens = 20

    class _CachedResult(_FakePydanticResult):
        def usage(self):
            return _CachedUsage()

    out = from_pydantic_result(_CachedResult())
    assert out.usage == {
        "input_tokens": 120,
        "output_tokens": 40,
        "cache_read_tokens": 100,
        "cache_write_tokens": 20,
    }
    usage_events = [e for e in out.trace if e["type"] == "usage"]
    assert usage_events[-1]["cache_read_tokens"] == 100
    assert usage_events[-1]["cache_write_tokens"] == 20


def test_from_pydantic_result_omits_cache_keys_when_reporting_none():
    out = from_pydantic_result(_FakePydanticResult())
    assert "cache_read_tokens" not in out.usage
    usage_events = [e for e in out.trace if e["type"] == "usage"]
    assert "cache_read_tokens" not in usage_events[-1]
