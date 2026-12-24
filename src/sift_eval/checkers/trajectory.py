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
            # A call made in the same model reply could not use the earlier call's result.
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
                if allow_same_turn or prev_turn != after_turn:
                    satisfied = True
                    break
            if not satisfied:
                reasons.append(
                    f"tool {after_tool!r} called without prior successful {before_tool!r}"
                )
                break

    # Rules that a call with unrecorded arguments leaves open.
    unsure: list[str] = []
    for rule in cfg.get("tool_args", []):
        tname = str(rule["tool"])
        expected_args = rule.get("match", {})
        match_all = bool(rule.get("all", False))
        matching_calls = [c for c in calls if str(c.get("name")) == tname]
        if not matching_calls:
            reasons.append(f"tool_args rule for {tname!r} had 0 invocations")
            continue
        recorded = [c for c in matching_calls if c.get("args_recorded") is not False]
        checks_passed = [_is_subset(expected_args, c.get("args") or {}) for c in recorded]
        has_unrecorded = bool(expected_args) and len(recorded) < len(matching_calls)
        open_rule = f"args of a {tname!r} call were not recorded, cannot match {expected_args!r}"
        if match_all:
            if expected_args and not all(checks_passed):
                reasons.append(f"not all {tname!r} calls matched args {expected_args!r}")
            elif has_unrecorded:
                unsure.append(open_rule)
        elif expected_args and not any(checks_passed):
            if has_unrecorded:
                unsure.append(open_rule)
            else:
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

    verdict = "fail" if reasons else "uncertain" if unsure else "pass"
    ok = verdict == "pass"
    reasons += unsure
    metrics: dict[str, Any] = {
        "tool_calls": len(calls),
        "turns": turns,
        "tool_errors": tool_errors,
        "duration_ms": ctx.run.duration_ms,
    }
    if cost is not None:
        metrics["cost_usd"] = float(cost)

    # A fail is claimed only for what the record shows: a forbidden call that is in the
    # trace, or a cost or duration over its limit. A trace can lack calls (a line cut off
    # by a kill, an item a parser drops) and a cost can be partial, so more of the record
    # could only add to those. Every other rule, and a pass, could flip with the missing
    # part. Counts of calls and errors are not claimed: a Codex trace saved by an earlier
    # parser records one action twice. The duration is sift's own measurement, so a pass
    # on it alone stands.
    over_cost = (
        "max_cost_usd" in cfg and cost is not None and float(cost) > float(cfg["max_cost_usd"])
    )
    over_duration = "max_duration_ms" in cfg and ctx.run.duration_ms > int(cfg["max_duration_ms"])
    called_forbidden = any(str(tool) in called_set for tool in cfg.get("forbidden_tools", []))
    # A cost worked out from the config's prices can be too high as well as too low: a
    # table without `cached_input` charges cached tokens at the full input price.
    cost_is_a_floor = (ctx.run.usage or {}).get("cost_from") != "prices"
    record_shows_fail = called_forbidden or (over_cost and cost_is_a_floor) or over_duration
    only_duration_rule = set(cfg) == {"max_duration_ms"}
    assumptions: list[dict[str, Any]] | None = (
        [] if record_shows_fail or (ok and only_duration_rule) else None
    )

    return CheckResult(
        name=check.name,
        type=check.type,
        layer=check.layer,
        verdict=verdict,
        score={"pass": 1.0, "fail": 0.0, "uncertain": None}[verdict],
        metrics=metrics,
        notes="trajectory ok" if ok else "; ".join(reasons),
        details={"reasons": reasons, "tools_called": called_names},
        assumptions=assumptions,
    )
