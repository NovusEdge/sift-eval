from __future__ import annotations

from typing import Any

from sift_eval.checkers import CheckContext, error_result
from sift_eval.checkers.output import _is_subset
from sift_eval.models import CheckResult, CheckSpec
from sift_eval.store import load_trace

_TOOL_RULE_KEYS = frozenset(
    {
        "required_tools",
        "forbidden_tools",
        "ordered_pairs",
        "tool_args",
        "max_tool_calls",
        "max_turns",
        "max_tool_errors",
    }
)


def check_trajectory(check: CheckSpec, ctx: CheckContext) -> CheckResult:
    cfg = check.config
    trace_path = ctx.run_dir / "trace.jsonl"
    needs_trace = any(k in cfg for k in _TOOL_RULE_KEYS)

    if needs_trace and not trace_path.is_file():
        return error_result(check, "trace.jsonl is missing but trajectory tool/turn rules are configured")

    events, bad_lines = load_trace(trace_path)
    if needs_trace and bad_lines:
        # The missing lines could hold the tool call a rule forbids, so the rules cannot be judged.
        return error_result(check, f"trace.jsonl has {bad_lines} unreadable line(s)")
    calls = [e for e in events if e.get("type") == "tool_call"]
    results = [e for e in events if e.get("type") == "tool_result"]
    result_by_id = {str(r.get("id")): r for r in results if r.get("id") is not None}

    called_names = [str(c.get("name", "")) for c in calls]
    called_set = set(called_names)
    turns = max((int(e.get("turn", 0) or 0) for e in events), default=0)
    tool_errors = sum(1 for r in results if bool(r.get("is_error", False)))

    reasons: list[str] = []

    for req in cfg.get("required_tools", []):
        if str(req) not in called_set:
            reasons.append(f"missing required tool {req!r}")

    for forb in cfg.get("forbidden_tools", []):
        if str(forb) in called_set:
            reasons.append(f"called forbidden tool {forb!r}")

    allow_same_turn = bool(cfg.get("allow_same_turn", False))
    for pair in cfg.get("ordered_pairs", []):
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            return error_result(check, f"Invalid ordered_pairs entry: {pair!r}")
        before_tool, after_tool = str(pair[0]), str(pair[1])
        for idx, call in enumerate(calls):
            if str(call.get("name")) != after_tool:
                continue
            after_turn = int(call.get("turn", 0) or 0)
            satisfied = False
            for prev in calls[:idx]:
                if str(prev.get("name")) != before_tool:
                    continue
                prev_id = prev.get("id")
                prev_res = result_by_id.get(str(prev_id)) if prev_id is not None else None
                if prev_res is not None and bool(prev_res.get("is_error", False)):
                    continue
                prev_turn = int(prev.get("turn", 0) or 0)
                if allow_same_turn or prev_turn < after_turn:
                    satisfied = True
                    break
            if not satisfied:
                reasons.append(
                    f"tool {after_tool!r} called without prior successful {before_tool!r}"
                )
                break

    for rule in cfg.get("tool_args", []):
        tname = str(rule["tool"])
        expected_args = rule.get("match", {})
        match_all = bool(rule.get("all", False))
        matching_calls = [c for c in calls if str(c.get("name")) == tname]
        if not matching_calls:
            reasons.append(f"tool_args rule for {tname!r} had 0 invocations")
            continue
        checks_passed = [_is_subset(expected_args, c.get("args") or {}) for c in matching_calls]
        if match_all and not all(checks_passed):
            reasons.append(f"not all {tname!r} calls matched args {expected_args!r}")
        elif not match_all and not any(checks_passed):
            reasons.append(f"no {tname!r} call matched args {expected_args!r}")

    if "max_tool_calls" in cfg and len(calls) > int(cfg["max_tool_calls"]):
        reasons.append(f"tool_calls={len(calls)} > max_tool_calls={int(cfg['max_tool_calls'])}")
    if "max_turns" in cfg and turns > int(cfg["max_turns"]):
        reasons.append(f"turns={turns} > max_turns={int(cfg['max_turns'])}")
    if "max_tool_errors" in cfg and tool_errors > int(cfg["max_tool_errors"]):
        reasons.append(f"tool_errors={tool_errors} > max_tool_errors={int(cfg['max_tool_errors'])}")

    cost = (ctx.run.usage or {}).get("cost_usd")
    if "max_cost_usd" in cfg and cost is not None and float(cost) > float(cfg["max_cost_usd"]):
        reasons.append(f"cost_usd={cost} > max_cost_usd={float(cfg['max_cost_usd'])}")
    if "max_duration_ms" in cfg and ctx.run.duration_ms > int(cfg["max_duration_ms"]):
        reasons.append(
            f"duration_ms={ctx.run.duration_ms} > max_duration_ms={int(cfg['max_duration_ms'])}"
        )

    ok = not reasons
    metrics: dict[str, Any] = {
        "tool_calls": len(calls),
        "turns": turns,
        "tool_errors": tool_errors,
        "duration_ms": ctx.run.duration_ms,
    }
    if cost is not None:
        metrics["cost_usd"] = float(cost)

    # A fail is claimed only for what the record shows: a forbidden call that is in the
    # trace, or a count, cost or duration over its limit. A trace can lack calls (a line
    # cut off by a kill, an item a parser drops) and a cost can be partial, so more of the
    # record could only raise those. Every other rule, and a pass, could flip with the
    # missing part. The duration is sift's own measurement, so a pass on it alone stands.
    over_tool_calls = "max_tool_calls" in cfg and len(calls) > int(cfg["max_tool_calls"])
    over_tool_errors = "max_tool_errors" in cfg and tool_errors > int(cfg["max_tool_errors"])
    over_cost = (
        "max_cost_usd" in cfg and cost is not None and float(cost) > float(cfg["max_cost_usd"])
    )
    over_duration = "max_duration_ms" in cfg and ctx.run.duration_ms > int(cfg["max_duration_ms"])
    called_forbidden = any(str(tool) in called_set for tool in cfg.get("forbidden_tools", []))
    record_shows_fail = (
        called_forbidden or over_tool_calls or over_tool_errors or over_cost or over_duration
    )
    only_duration_rule = set(cfg) == {"max_duration_ms"}
    assumptions: list[dict[str, Any]] | None = (
        [] if record_shows_fail or (ok and only_duration_rule) else None
    )

    return CheckResult(
        name=check.name,
        type=check.type,
        layer=check.layer,
        verdict="pass" if ok else "fail",
        score=1.0 if ok else 0.0,
        metrics=metrics,
        notes="trajectory ok" if ok else "; ".join(reasons),
        details={"reasons": reasons, "tools_called": called_names},
        assumptions=assumptions,
    )
