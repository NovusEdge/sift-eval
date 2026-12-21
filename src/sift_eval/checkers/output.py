from __future__ import annotations

import json
import re
from typing import Any

from sift_eval.checkers import CheckContext
from sift_eval.models import CheckResult, CheckSpec


def _is_subset(expected: Any, actual: Any) -> bool:
    if isinstance(expected, dict):
        if not isinstance(actual, dict):
            return False
        return all(k in actual and _is_subset(v, actual[k]) for k, v in expected.items())
    if isinstance(expected, list):
        if not isinstance(actual, list) or len(expected) != len(actual):
            return False
        return all(_is_subset(e, a) for e, a in zip(expected, actual))
    return expected == actual


def check_output(check: CheckSpec, ctx: CheckContext) -> CheckResult:
    out_path = ctx.run_dir / "output.txt"
    text = out_path.read_text(encoding="utf-8", errors="replace") if out_path.is_file() else ""
    reasons: list[str] = []

    contains = check.config.get("contains")
    if contains is not None:
        items = [contains] if isinstance(contains, str) else list(contains)
        for sub in items:
            if str(sub) not in text:
                reasons.append(f"output missing {sub!r}")

    not_contains = check.config.get("not_contains")
    if not_contains is not None:
        items = [not_contains] if isinstance(not_contains, str) else list(not_contains)
        for sub in items:
            if str(sub) in text:
                reasons.append(f"output contained forbidden {sub!r}")

    regex = check.config.get("regex")
    if regex is not None and not re.search(str(regex), text):
        reasons.append(f"output did not match regex {regex!r}")

    need_json = bool(check.config.get("json_valid", False)) or "json_subset" in check.config
    parsed: Any = None
    json_ok = False
    if need_json:
        try:
            parsed = json.loads(text)
            json_ok = True
        except json.JSONDecodeError as exc:
            reasons.append(f"invalid JSON: {exc.msg}")

    if "json_subset" in check.config and json_ok:
        if not _is_subset(check.config["json_subset"], parsed):
            reasons.append("parsed JSON did not satisfy json_subset")

    ok = not reasons
    return CheckResult(
        name=check.name,
        type=check.type,
        layer=check.layer,
        verdict="pass" if ok else "fail",
        score=1.0 if ok else 0.0,
        notes="ok" if ok else "; ".join(reasons),
        details={"reasons": reasons},
    )
