from __future__ import annotations

import json
from typing import Any

from sift_eval.models import TraceRecorder

KNOWN_PARSERS = ("claude", "codex", "pi", "opencode")


def resolve_parser(configured: str, agent: dict[str, Any] | None) -> str:
    """The parser for a trial: the configured one, or for "auto" the program the runner reported."""
    if configured != "auto":
        return configured
    program = (agent or {}).get("program")
    return program if program in KNOWN_PARSERS else "none"


def _as_int(v: Any, default: int = 0) -> int:
    if isinstance(v, bool) or v is None:
        return default
    try:
        return int(v)
    except (ValueError, TypeError, OverflowError):
        return default


def _as_float(v: Any) -> float | None:
    if isinstance(v, bool) or v is None:
        return None
    try:
        return float(v)
    except (ValueError, TypeError):
        return None


def _parse_json_lines(raw_text: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    # Not splitlines: it also breaks on U+2028 and U+0085, which JSON allows raw inside a
    # string, so a message holding one would be cut in two and dropped.
    for line in raw_text.split("\n"):
        s = line.strip()
        if not s or not s.startswith("{"):
            continue
        try:
            obj = json.loads(s)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict):
            rows.append(obj)
    return rows


def _message_blocks(row: dict[str, Any]) -> list[dict[str, Any]]:
    raw_msg = row.get("message")
    content = raw_msg.get("content") if isinstance(raw_msg, dict) else None
    return [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []


# Items of `codex exec --json` that are not something the agent did.
_CODEX_ITEMS_THAT_ARE_NOT_CALLS = frozenset(
    {"reasoning", "todo_list", "error", "function_call_output", "hook_prompt", "sub_agent_activity"}
)
_CODEX_RESULT_FIELDS = frozenset({"aggregated_output", "output", "error", "result", "exit_code"})


def _codex_call(item: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """The name and arguments of the call one Codex item reports.

    The field names follow ThreadItemDetails in codex-rs/exec/src/exec_events.rs.
    """
    itype = str(item.get("type", ""))
    if itype == "command_execution":
        return itype, {"command": item.get("command", "")}
    if itype == "tool_call" and item.get("tool"):
        # Codex prints the tool's name for these and never its input or output.
        return str(item["tool"]), {}
    if itype == "mcp_tool_call":
        # Named as Claude Code names an MCP tool, so one decision pattern covers both.
        name = f"mcp__{item.get('server', '')}__{item.get('tool', '')}"
        arguments = item.get("arguments")
        return name, arguments if isinstance(arguments, dict) else {"arguments": arguments}
    arguments = item.get("arguments")
    if isinstance(arguments, dict):
        return str(item.get("name") or itype), arguments
    # An item this parser has no case for keeps every field it came with, so the trial
    # stays readable when Codex adds an item type.
    kept = {
        key: value
        for key, value in item.items()
        if key not in ("id", "type") and key not in _CODEX_RESULT_FIELDS
    }
    return str(item.get("name") or item.get("tool") or itype), kept


def reported_model(parser: str, raw_text: str) -> str | None:
    """The model the agent's own output names for its first reply, or None.

    Claude Code and pi put it on each assistant message. `codex exec --json` does not
    print a model anywhere, so codex always gives None.
    """
    kind = parser.lower().strip()
    for row in _parse_json_lines(raw_text):
        message = row.get("message")
        if not isinstance(message, dict):
            continue
        is_reply = (kind == "claude" and row.get("type") == "assistant") or (
            kind == "pi" and row.get("type") == "message_end" and message.get("role") == "assistant"
        )
        model = message.get("model")
        if is_reply and isinstance(model, str) and model:
            return model
    return None


def reported_setup(parser: str, raw_text: str) -> dict[str, Any]:
    """What Claude Code says it started with: the names of its plugins, skills and MCP
    servers, and how many hooks ran. Empty for the other programs, which print no such list.

    The lists hold what the program ships with as well as what the person installed, so
    two trials are compared by their lists, not by whether a list is empty.
    """
    if parser.lower().strip() != "claude":
        return {}
    rows = _parse_json_lines(raw_text)
    init = next(
        (row for row in rows if row.get("type") == "system" and row.get("subtype") == "init"),
        None,
    )
    if init is None:
        return {}
    setup: dict[str, Any] = {}
    for kind in ("plugins", "skills", "mcp_servers"):
        entries = init.get(kind)
        # Skills are listed as names, plugins and MCP servers as objects with a name.
        names = [
            entry.get("name") if isinstance(entry, dict) else entry
            for entry in (entries if isinstance(entries, list) else [])
        ]
        setup[kind] = sorted(name for name in names if isinstance(name, str))
    setup["hooks_run"] = sum(
        1 for row in rows if row.get("type") == "system" and row.get("subtype") == "hook_started"
    )
    return setup


def parse_agent_output(
    parser: str, raw_text: str
) -> tuple[str, list[dict[str, Any]], dict[str, Any] | None, list[str]]:
    """Best-effort CLI agent JSONL parser returning (final_output, trace_events, usage, warnings)."""
    kind = parser.lower().strip()
    if kind in ("", "none"):
        return raw_text, [], None, []

    rows = _parse_json_lines(raw_text)
    if not rows:
        return raw_text, [], None, [f"trace_parser={kind!r}: no JSONL events found; kept raw output"]

    rec = TraceRecorder()
    last_text = ""
    turn = 0
    total_cost: float | None = None
    # in_tok is all input the model read, the part served from a cache included, for
    # every program. Each reports that part differently, so each branch adds it up.
    in_tok = 0
    out_tok = 0
    cache_read = 0
    cache_write = 0
    cache_reported = False

    if kind == "claude":
        for row in rows:
            rtype = row.get("type")
            if rtype == "assistant":
                turn += 1
                for block in _message_blocks(row):
                    btype = block.get("type")
                    if btype == "tool_use":
                        raw_inp = block.get("input")
                        rec.tool_call(
                            str(block.get("id", "")),
                            str(block.get("name", "")),
                            raw_inp if isinstance(raw_inp, dict) else {},
                            turn=turn,
                        )
                    elif btype == "text":
                        txt = str(block.get("text", ""))
                        if txt:
                            last_text = txt
                            rec.message("assistant", txt, turn=turn)
            elif rtype == "user":
                for block in _message_blocks(row):
                    if block.get("type") == "tool_result":
                        rec.tool_result(
                            str(block.get("tool_use_id", "")),
                            str(block.get("name", "")),
                            block.get("content", ""),
                            is_error=bool(block.get("is_error", False)),
                            turn=max(turn, 1),
                        )
            elif rtype == "result":
                if isinstance(row.get("result"), str):
                    last_text = row["result"]
                cost_val = _as_float(row.get("total_cost_usd"))
                if cost_val is not None:
                    total_cost = cost_val
                raw_u = row.get("usage")
                u = raw_u if isinstance(raw_u, dict) else {}
                # Claude Code's input_tokens leaves out what was read from or written to
                # the cache, which is nearly all of a session's input.
                read = _as_int(u.get("cache_read_input_tokens"))
                written = _as_int(u.get("cache_creation_input_tokens"))
                in_tok += _as_int(u.get("input_tokens")) + read + written
                out_tok += _as_int(u.get("output_tokens"))
                cache_read += read
                cache_write += written
                cache_reported = cache_reported or "cache_read_input_tokens" in u

    elif kind == "codex":
        for row in rows:
            rtype = str(row.get("type", ""))
            # An item is printed when it starts, as it changes and when it is done. Only
            # the last print holds the outcome, and counting the others repeats the call.
            if rtype in ("item.started", "item.updated"):
                continue
            raw_item = row.get("item")
            item: dict[str, Any] = raw_item if isinstance(raw_item, dict) else row
            itype = str(item.get("type", ""))
            is_done_item = rtype == "item.completed" and isinstance(raw_item, dict) and bool(itype)
            if rtype in ("item.completed", "message") and itype in ("agent_message", "message"):
                turn += 1
                txt = str(item.get("text", item.get("content", "")))
                if txt:
                    last_text = txt
                    rec.message("assistant", txt, turn=turn)
            elif itype in _CODEX_ITEMS_THAT_ARE_NOT_CALLS:
                continue
            elif is_done_item or itype in ("command_execution", "tool_call", "function_call"):
                turn = max(turn, 1)
                cid = str(item.get("id", f"codex_{len(rec.events)}"))
                name, args = _codex_call(item)
                rec.tool_call(cid, name, args, turn=turn)
                failed = item.get("exit_code") not in (0, None) or item.get("status") == "failed"
                for result_field in ("aggregated_output", "output", "error", "result"):
                    if item.get(result_field) is not None:
                        rec.tool_result(
                            cid, name, item[result_field], is_error=failed, turn=turn
                        )
                        break
            elif rtype == "turn.completed":
                raw_u = row.get("usage")
                u = raw_u if isinstance(raw_u, dict) else {}
                # Codex's input_tokens already holds the cached part.
                in_tok += _as_int(u.get("input_tokens"))
                out_tok += _as_int(u.get("output_tokens"))
                cache_read += _as_int(u.get("cached_input_tokens"))
                cache_write += _as_int(u.get("cache_write_input_tokens"))
                cache_reported = cache_reported or "cached_input_tokens" in u

    elif kind == "pi":
        for row in rows:
            rtype = str(row.get("type", ""))
            if rtype == "message_end":
                raw_msg = row.get("message")
                if not isinstance(raw_msg, dict):
                    continue
                msg = raw_msg
                role = str(msg.get("role", ""))
                if role == "assistant":
                    turn += 1
                    content = msg.get("content")
                    for block in content if isinstance(content, list) else []:
                        if not isinstance(block, dict):
                            continue
                        if block.get("type") == "text":
                            txt = str(block.get("text", ""))
                            if txt:
                                last_text = txt
                                rec.message("assistant", txt, turn=turn)
                        elif block.get("type") == "toolCall":
                            raw_pi_args = block.get("arguments")
                            rec.tool_call(
                                str(block.get("id", "")),
                                str(block.get("name", "")),
                                raw_pi_args if isinstance(raw_pi_args, dict) else {},
                                turn=turn,
                            )
                    raw_u = msg.get("usage")
                    u = raw_u if isinstance(raw_u, dict) else {}
                    read, written = _as_int(u.get("cacheRead")), _as_int(u.get("cacheWrite"))
                    in_tok += _as_int(u.get("input", u.get("inputTokens", 0))) + read + written
                    out_tok += _as_int(u.get("output", u.get("outputTokens", 0)))
                    cache_read += read
                    cache_write += written
                    cache_reported = cache_reported or "cacheRead" in u
                    cost_obj = u.get("cost")
                    if isinstance(cost_obj, dict):
                        cost_val = _as_float(cost_obj.get("total"))
                        if cost_val is not None:
                            total_cost = (total_cost or 0.0) + cost_val
                elif role == "toolResult":
                    rec.tool_result(
                        str(msg.get("toolCallId", "")),
                        str(msg.get("toolName", "")),
                        msg.get("content", ""),
                        is_error=bool(msg.get("isError", False)),
                        turn=max(turn, 1),
                    )

    elif kind == "opencode":
        # `opencode run --format json` prints one finished part per line, each under `part`.
        for row in rows:
            rtype = str(row.get("type", ""))
            raw_part = row.get("part")
            part: dict[str, Any] = raw_part if isinstance(raw_part, dict) else {}
            if rtype == "step_start":
                turn += 1
            # A synthetic part is text opencode wrote itself, such as the "Continue if you
            # have next steps" prompt after it compacts the context. It is not the agent's.
            elif rtype == "text" and part.get("synthetic") is not True:
                txt = part.get("text")
                if isinstance(txt, str) and txt:
                    last_text = txt
                    rec.message("assistant", txt, turn=max(turn, 1))
            elif rtype == "tool_use":
                raw_state = part.get("state")
                state: dict[str, Any] = raw_state if isinstance(raw_state, dict) else {}
                cid = str(part.get("callID", ""))
                name = str(part.get("tool", ""))
                raw_input = state.get("input")
                rec.tool_call(
                    cid, name, raw_input if isinstance(raw_input, dict) else {}, turn=max(turn, 1)
                )
                failed = state.get("status") == "error"
                rec.tool_result(
                    cid,
                    name,
                    state.get("error", "") if failed else state.get("output", ""),
                    is_error=failed,
                    turn=max(turn, 1),
                )
            elif rtype == "step_finish":
                raw_tokens = part.get("tokens")
                tokens = raw_tokens if isinstance(raw_tokens, dict) else {}
                raw_cache = tokens.get("cache")
                cache = raw_cache if isinstance(raw_cache, dict) else {}
                read, written = _as_int(cache.get("read")), _as_int(cache.get("write"))
                in_tok += _as_int(tokens.get("input")) + read + written
                cache_read += read
                cache_write += written
                cache_reported = cache_reported or "read" in cache
                # opencode reports reasoning tokens apart from output; they are billed as output.
                out_tok += _as_int(tokens.get("output")) + _as_int(tokens.get("reasoning"))
                cost_val = _as_float(part.get("cost"))
                if cost_val is not None:
                    total_cost = (total_cost or 0.0) + cost_val
    else:
        return raw_text, [], None, [f"Unknown trace_parser {kind!r}; kept raw output"]

    usage: dict[str, Any] | None = None
    if in_tok or out_tok or total_cost is not None:
        usage = {"input_tokens": in_tok, "output_tokens": out_tok}
        if cache_reported:
            # Left out when the program printed no cache figures, which is not the same
            # as having used no cache.
            usage["cache_read_tokens"] = cache_read
            usage["cache_write_tokens"] = cache_write
        if total_cost is not None:
            usage["cost_usd"] = round(total_cost, 10)
        rec.usage(input_tokens=in_tok, output_tokens=out_tok, cost_usd=total_cost)

    final_output = last_text or raw_text
    return final_output, rec.events, usage, []
