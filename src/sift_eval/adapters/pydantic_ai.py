from __future__ import annotations

import json
from collections.abc import Iterable
from typing import Any

from sift_eval.models import TargetOutput, TraceRecorder


def _parse_args(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        try:
            loaded = json.loads(raw)
            if isinstance(loaded, dict):
                return loaded
        except json.JSONDecodeError:
            pass
        return {"raw": raw}
    args_dict_fn = getattr(raw, "args_dict", None)
    if callable(args_dict_fn):
        res = args_dict_fn()
        if isinstance(res, dict):
            return dict(res)
    return {}


def from_pydantic_result(result: Any) -> TargetOutput:
    """Duck-typed converter from a Pydantic AI RunResult into sift TargetOutput."""
    raw_output = getattr(result, "output", getattr(result, "data", ""))
    model_dump_json_fn = getattr(raw_output, "model_dump_json", None)
    if isinstance(raw_output, str):
        output_text = raw_output
    elif callable(model_dump_json_fn):
        output_text = str(model_dump_json_fn())
    else:
        output_text = json.dumps(raw_output, default=str)

    rec = TraceRecorder()
    all_messages_fn = getattr(result, "all_messages", None)
    raw_messages = all_messages_fn() if callable(all_messages_fn) else []
    messages = raw_messages if isinstance(raw_messages, Iterable) else []

    turn = 0
    for msg in messages:
        kind = getattr(msg, "kind", "")
        if kind == "response":
            turn += 1
        cur_turn = max(turn, 1)
        parts = getattr(msg, "parts", [])
        if not isinstance(parts, Iterable):
            continue
        for part in parts:
            pkind = getattr(part, "part_kind", "")
            if pkind == "user-prompt":
                rec.message("user", getattr(part, "content", ""), turn=cur_turn)
            elif pkind == "system-prompt":
                rec.message("system", getattr(part, "content", ""), turn=cur_turn)
            elif pkind == "text":
                rec.message("assistant", getattr(part, "content", ""), turn=cur_turn)
            elif pkind == "tool-call":
                rec.tool_call(
                    str(getattr(part, "tool_call_id", "")),
                    str(getattr(part, "tool_name", "")),
                    _parse_args(getattr(part, "args", None)),
                    turn=cur_turn,
                )
            elif pkind in ("tool-return", "retry-prompt"):
                rec.tool_result(
                    str(getattr(part, "tool_call_id", "")),
                    str(getattr(part, "tool_name", "")),
                    getattr(part, "content", ""),
                    is_error=(pkind == "retry-prompt"),
                    turn=cur_turn,
                )

    usage_dict: dict[str, Any] | None = None
    usage_fn = getattr(result, "usage", None)
    if callable(usage_fn):
        u = usage_fn()
        in_tok = int(getattr(u, "input_tokens", getattr(u, "request_tokens", 0)) or 0)
        out_tok = int(getattr(u, "output_tokens", getattr(u, "response_tokens", 0)) or 0)
        # pydantic_ai splits prompt tokens into cache read and cache write; without
        # these the cached part is billed at the full input rate (#153).
        read_tok = int(getattr(u, "cache_read_tokens", 0) or 0)
        write_tok = int(getattr(u, "cache_write_tokens", 0) or 0)
        usage_dict = {"input_tokens": in_tok, "output_tokens": out_tok}
        if read_tok:
            usage_dict["cache_read_tokens"] = read_tok
        if write_tok:
            usage_dict["cache_write_tokens"] = write_tok
        rec.usage(
            input_tokens=in_tok,
            output_tokens=out_tok,
            cache_read_tokens=read_tok,
            cache_write_tokens=write_tok,
        )

    return TargetOutput(output=output_text, trace=rec.events, usage=usage_dict)
