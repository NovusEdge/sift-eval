from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from typing import Any

from sift_eval.models import TraceRecorder
from sift_eval.store import parse_time

KNOWN_PARSERS = ("claude", "codex", "pi", "opencode")

# Goes up by one with every change to what a parser makes of the same output. Each trial
# saves the number its trace was written with, so a report can say which trials an
# earlier parser read. tests/test_reparse.py fails when the parsers' output changes and
# this number does not.
PARSER_REVISION = 2

CUT_OFF_WARNING = (
    "the model's last reply was cut off at its output token limit, so the agent stopped "
    "before it was done"
)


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
    except (ValueError, TypeError, OverflowError):
        return None


def _as_whole(v: Any) -> int | None:
    """A number the program printed, or None: an absent exit code must not read as 0."""
    return v if isinstance(v, int) and not isinstance(v, bool) else None


def _iso_utc(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _time_from_text(v: Any) -> str | None:
    try:
        return _iso_utc(parse_time(v))
    except (TypeError, ValueError, OverflowError):
        return None


def _time_from_epoch_ms(v: Any, *, plus_ms: int = 0) -> str | None:
    if _as_whole(v) is None:
        return None
    try:
        epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)
        return _iso_utc(epoch + timedelta(milliseconds=v + plus_ms))
    except OverflowError:
        return None


# How Claude Code opens the result of a Bash command that ran and failed. It prints no
# field for the code, and a call it refused to run has no such line.
_CLAUDE_EXIT_LINE = re.compile(r"Exit code (\d+)(?:\n|$)")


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
    {"todo_list", "error", "function_call_output", "hook_prompt", "sub_agent_activity"}
)
# An item type outside this list and the messages is recorded as `unknown_item`, so that a
# type Codex adds later is not counted as a tool call before anyone knows what it is.
_CODEX_CALL_ITEMS = frozenset(
    {
        "command_execution",
        "file_change",
        "mcp_tool_call",
        "collab_tool_call",
        "web_search",
        "tool_call",
        "function_call",
    }
)
_CODEX_MESSAGE_ITEMS = frozenset({"agent_message", "message"})
# The fields a result's output is read from, the first one present.
_CODEX_OUTPUT_FIELDS = ("aggregated_output", "output", "error", "result")
_CODEX_RESULT_FIELDS = frozenset({*_CODEX_OUTPUT_FIELDS, "exit_code"})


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
    # The remaining types have no arguments field of their own, so every field is kept.
    kept = {
        key: value
        for key, value in item.items()
        if key not in ("id", "type") and key not in _CODEX_RESULT_FIELDS
    }
    return str(item.get("name") or item.get("tool") or itype), kept


def _is_codex_wrapper(item: dict[str, Any]) -> bool:
    return item.get("type") == "tool_call" and item.get("tool") == "exec"


def _codex_wrappers_with_actions(rows: list[dict[str, Any]]) -> set[str]:
    """The ids of the `exec` calls that Codex printed other calls inside of.

    `exec` is the model's one call, running code; each command or file change the code does
    is printed as its own item between the `exec` item's start and its completion.
    """
    wrappers: set[str] = set()
    open_id = ""
    for row in rows:
        item = row.get("item")
        if not isinstance(item, dict):
            continue
        if _is_codex_wrapper(item):
            open_id = str(item.get("id", "")) if row.get("type") == "item.started" else ""
        # str(): a `type` that is a list or an object cannot be looked up in a set.
        elif open_id and str(item.get("type", "")) in _CODEX_CALL_ITEMS:
            wrappers.add(open_id)
    return wrappers


def _read_codex_items(rows: list[dict[str, Any]], rec: TraceRecorder) -> str:
    """Record what `codex exec --json` printed; return the agent's last message.

    The output marks no boundary between model replies. A reply is taken to end when a
    call's result arrives: the next reasoning, message or call belongs to a new one, and
    calls that start before that share a reply. Inside an `exec` call the model sees no
    result until the `exec` call itself completes.
    """
    wrappers = _codex_wrappers_with_actions(rows)
    last_text = ""
    turn = 0
    result_arrived = False
    open_wrapper = ""
    seen: set[str] = set()
    events: dict[str, dict[str, Any]] = {}
    for index, row in enumerate(rows):
        rtype = str(row.get("type", ""))
        if rtype == "item.updated":
            continue
        raw_item = row.get("item")
        item: dict[str, Any] = raw_item if isinstance(raw_item, dict) else row
        itype = str(item.get("type", ""))
        if isinstance(raw_item, dict):
            if not itype or itype in _CODEX_ITEMS_THAT_ARE_NOT_CALLS:
                # An older output format prints a call's result as an item of its own.
                result_arrived = result_arrived or itype == "function_call_output"
                continue
        elif itype not in ("command_execution", "tool_call", "function_call", "message"):
            continue
        started = rtype == "item.started"
        is_message = itype in _CODEX_MESSAGE_ITEMS
        if is_message and rtype not in ("item.completed", "message"):
            continue
        cid = str(item.get("id") or f"codex_{index}")

        is_known = is_message or itype == "reasoning" or itype in _CODEX_CALL_ITEMS
        if is_known and cid not in seen:
            seen.add(cid)
            if not open_wrapper and (turn == 0 or result_arrived):
                turn += 1
                result_arrived = False

        if is_message:
            text = str(item.get("text", item.get("content", "")))
            if text:
                last_text = text
                rec.message("assistant", text, turn=turn)
            continue
        if itype == "reasoning":
            continue
        if not is_known:
            if cid not in events:
                events[cid] = {"type": "unknown_item", "id": cid, "turn": max(turn, 1)}
                rec.events.append(events[cid])
            events[cid]["item"] = item
            continue
        if cid in wrappers:
            open_wrapper = cid if started else ""
            result_arrived = result_arrived or not started
            continue

        name, args = _codex_call(item)
        if cid not in events:
            rec.tool_call(cid, name, args, turn=turn)
            events[cid] = rec.events[-1]
        call = events[cid]
        call["name"], call["args"] = name, args
        if itype == "tool_call" and item.get("tool"):
            call["args_recorded"] = False
        if started:
            continue
        failed = item.get("exit_code") not in (0, None) or item.get("status") == "failed"
        output = next(
            (item[key] for key in _CODEX_OUTPUT_FIELDS if item.get(key) is not None), None
        )
        # A finished call always gets a result, even an empty one: a completed file change
        # prints no output, and without a result it would read as a call that was cut off.
        rec.tool_result(
            cid,
            name,
            "" if output is None else output,
            is_error=failed,
            turn=call["turn"],
            exit_code=_as_whole(item.get("exit_code")),
        )
        if not open_wrapper:
            result_arrived = True
    return last_text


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
    # Why the last reply ended, for opencode and pi, which exit 0 also when the model ran
    # out of output tokens. Claude Code and Codex report that as an error.
    last_reply_ended = None

    if kind == "claude":
        # One reply is printed as one row for each content block, all with its message id.
        # Looked up and not compared with the row before, since subagents' rows interleave.
        turn_of_reply: dict[str, int] = {}
        bash_calls: set[str] = set()
        for row in rows:
            rtype = row.get("type")
            at = _time_from_text(row.get("timestamp"))
            if rtype == "assistant":
                message = row.get("message")
                reply_id = str(message.get("id") or "") if isinstance(message, dict) else ""
                if reply_id not in turn_of_reply:
                    turn += 1
                    if reply_id:
                        turn_of_reply[reply_id] = turn
                reply_turn = turn_of_reply.get(reply_id, turn)
                for block in _message_blocks(row):
                    btype = block.get("type")
                    if btype == "tool_use":
                        raw_inp = block.get("input")
                        if block.get("name") == "Bash":
                            bash_calls.add(str(block.get("id", "")))
                        rec.tool_call(
                            str(block.get("id", "")),
                            str(block.get("name", "")),
                            raw_inp if isinstance(raw_inp, dict) else {},
                            turn=reply_turn,
                            at=at,
                        )
                    elif btype == "text":
                        txt = str(block.get("text", ""))
                        if txt:
                            last_text = txt
                            rec.message("assistant", txt, turn=reply_turn, at=at)
            elif rtype == "user":
                for block in _message_blocks(row):
                    if block.get("type") == "tool_result":
                        cid = str(block.get("tool_use_id", ""))
                        content = block.get("content", "")
                        failed = bool(block.get("is_error", False))
                        exit_line = (
                            _CLAUDE_EXIT_LINE.match(content)
                            if failed and cid in bash_calls and isinstance(content, str)
                            else None
                        )
                        rec.tool_result(
                            cid,
                            str(block.get("name", "")),
                            content,
                            is_error=failed,
                            turn=max(turn, 1),
                            at=at,
                            exit_code=int(exit_line[1]) if exit_line else None,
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
        last_text = _read_codex_items(rows, rec)
        for row in rows:
            if row.get("type") == "turn.completed":
                raw_u = row.get("usage")
                u = raw_u if isinstance(raw_u, dict) else {}
                # Codex's input_tokens already holds the cached part.
                in_tok += _as_int(u.get("input_tokens"))
                out_tok += _as_int(u.get("output_tokens"))
                cache_read += _as_int(u.get("cached_input_tokens"))
                cache_write += _as_int(u.get("cache_write_input_tokens"))
                cache_reported = cache_reported or "cached_input_tokens" in u

    elif kind == "pi":
        # The exit code is only on the execution's end row, not on the result message.
        exit_codes: dict[str, int] = {}
        for row in rows:
            result = row.get("result")
            if row.get("type") != "tool_execution_end" or not isinstance(result, dict):
                continue
            structured = result.get("structuredContent")
            if isinstance(structured, dict):
                code = _as_whole(structured.get("exit_code"))
                if code is not None:
                    exit_codes[str(row.get("toolCallId", ""))] = code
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
                    last_reply_ended = msg.get("stopReason")
                    # A reply's timestamp is when it began.
                    took = _as_whole(msg.get("durationMs"))
                    replied_at = (
                        None
                        if took is None
                        else _time_from_epoch_ms(msg.get("timestamp"), plus_ms=took)
                    )
                    content = msg.get("content")
                    for block in content if isinstance(content, list) else []:
                        if not isinstance(block, dict):
                            continue
                        if block.get("type") == "text":
                            txt = str(block.get("text", ""))
                            if txt:
                                last_text = txt
                                rec.message("assistant", txt, turn=turn, at=replied_at)
                        elif block.get("type") == "toolCall":
                            raw_pi_args = block.get("arguments")
                            rec.tool_call(
                                str(block.get("id", "")),
                                str(block.get("name", "")),
                                raw_pi_args if isinstance(raw_pi_args, dict) else {},
                                turn=turn,
                                at=replied_at,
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
                    cid = str(msg.get("toolCallId", ""))
                    rec.tool_result(
                        cid,
                        str(msg.get("toolName", "")),
                        msg.get("content", ""),
                        is_error=bool(msg.get("isError", False)),
                        turn=max(turn, 1),
                        ms=_as_whole(msg.get("durationMs")),
                        at=_time_from_epoch_ms(msg.get("timestamp")),
                        exit_code=exit_codes.get(cid),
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
                    raw_time = part.get("time")
                    ended = raw_time.get("end") if isinstance(raw_time, dict) else None
                    rec.message(
                        "assistant", txt, turn=max(turn, 1), at=_time_from_epoch_ms(ended)
                    )
            elif rtype == "tool_use":
                raw_state = part.get("state")
                state: dict[str, Any] = raw_state if isinstance(raw_state, dict) else {}
                cid = str(part.get("callID", ""))
                name = str(part.get("tool", ""))
                raw_input = state.get("input")
                raw_time = state.get("time")
                times: dict[str, Any] = raw_time if isinstance(raw_time, dict) else {}
                started, ended = _as_whole(times.get("start")), _as_whole(times.get("end"))
                rec.tool_call(
                    cid,
                    name,
                    raw_input if isinstance(raw_input, dict) else {},
                    turn=max(turn, 1),
                    at=_time_from_epoch_ms(started),
                )
                raw_metadata = state.get("metadata")
                metadata = raw_metadata if isinstance(raw_metadata, dict) else {}
                exit_code = _as_whole(metadata.get("exit")) if name == "bash" else None
                failed = state.get("status") == "error"
                rec.tool_result(
                    cid,
                    name,
                    state.get("error", "") if failed else state.get("output", ""),
                    is_error=failed,
                    turn=max(turn, 1),
                    ms=None if started is None or ended is None else ended - started,
                    at=_time_from_epoch_ms(ended),
                    exit_code=exit_code,
                )
            elif rtype == "step_finish":
                last_reply_ended = part.get("reason")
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
    warnings = [CUT_OFF_WARNING] if last_reply_ended == "length" else []
    return final_output, rec.events, usage, warnings
