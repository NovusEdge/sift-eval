from __future__ import annotations

import http.client
import json
import os
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request
from typing import Any, TypeGuard

from sift_eval.checkers import (
    CheckContext,
    diff_truncated_result,
    error_result,
    save_check_log,
)
from sift_eval.models import CheckResult, CheckSpec
from sift_eval.store import load_trace, read_trace_jsonl, shows_intent

_VERTEX_HOSTS: dict[str, str] = {
    "global": "aiplatform.googleapis.com",
    "us": "aiplatform.us.rep.googleapis.com",
    "eu": "aiplatform.eu.rep.googleapis.com",
}
# What `state_fields` can name.
STATE_FIELDS = ("intent", "prompt", "output", "diff", "trace_summary", "expected")
_DEFAULT_MODELS ={"vertex": "gemini-decision-2", "ollama": "pplx-decider-flash"}
_TOKEN_CACHE_TTL_SECS = 45 * 60
_token_lock = threading.Lock()
_cached_gcloud_token: tuple[str, float] | None = None


def _is_number(v: Any) -> TypeGuard[int | float]:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def clear_gcloud_token_cache() -> None:
    global _cached_gcloud_token
    with _token_lock:
        _cached_gcloud_token = None


def _get_gcloud_access_token() -> str:
    global _cached_gcloud_token
    now = time.monotonic()
    with _token_lock:
        if _cached_gcloud_token is not None:
            tok, expires_at = _cached_gcloud_token
            if now < expires_at:
                return tok
    try:
        res = subprocess.run(
            # On Windows it is gcloud.cmd, which is not found by the bare name.
            [shutil.which("gcloud") or "gcloud", "auth", "print-access-token"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=15,
            check=False,
        )
    except subprocess.SubprocessError as exc:
        raise RuntimeError(f"gcloud auth print-access-token failed: {exc}") from exc
    if res.returncode != 0 or not res.stdout.strip():
        raise RuntimeError(f"gcloud auth print-access-token failed: {res.stderr.strip()}")
    token = res.stdout.strip()
    with _token_lock:
        _cached_gcloud_token = (token, now + _TOKEN_CACHE_TTL_SECS)
    return token


def _truncate_text(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    marker = "\n... [truncated] ...\n"
    keep = max(0, max_chars - len(marker))
    head = keep // 2
    tail = keep - head
    return text[:head] + marker + (text[-tail:] if tail else "")


def format_tool_event(e: dict[str, Any], max_output_chars: int) -> str | None:
    et = e.get("type")
    if et == "tool_call":
        return f"- call {e.get('name')}({json.dumps(e.get('args', {}), sort_keys=True)})"
    if et == "tool_result":
        err = " [ERROR]" if e.get("is_error") else ""
        return f"  -> {e.get('name')}{err}: {str(e.get('output', ''))[:max_output_chars]}"
    return None


def _format_trace_summary(ctx: CheckContext) -> str:
    events = read_trace_jsonl(ctx.run_dir / "trace.jsonl")
    lines: list[str] = []
    for e in events:
        tool_line = format_tool_event(e, 300)
        if tool_line is not None:
            lines.append(tool_line)
        elif e.get("type") == "message" and e.get("role") == "assistant":
            lines.append(f"- assistant: {str(e.get('content', ''))[:300]}")
    return "\n".join(lines)


def _build_state_text(ctx: CheckContext, fields: list[str], max_chars: int) -> str:
    parts: list[str] = []
    # The intent goes first wherever it is listed: a text that is too long loses its middle.
    for f in sorted(fields, key=lambda name: name != "intent"):
        if f == "intent":
            parts.append(f"### Intent\n{ctx.task.intent}")
        elif f == "prompt":
            parts.append(f"### Prompt\n{ctx.task.prompt}")
        elif f == "output":
            p = ctx.run_dir / "output.txt"
            txt = p.read_text(encoding="utf-8", errors="replace") if p.is_file() else ""
            parts.append(f"### Output\n{txt}")
        elif f == "diff":
            p = ctx.run_dir / "diff.patch"
            txt = p.read_text(encoding="utf-8", errors="replace") if p.is_file() else ""
            parts.append(f"### Diff\n{txt}")
        elif f == "trace_summary":
            parts.append(f"### Trace Summary\n{_format_trace_summary(ctx)}")
        elif f == "expected":
            parts.append(f"### Expected\n{json.dumps(ctx.task.expected, indent=2, sort_keys=True)}")
    return _truncate_text("\n\n".join(parts), max_chars)


def _build_wire_questions(questions: list[dict[str, Any]]) -> tuple[dict[str, Any], str | None]:
    wire: dict[str, Any] = {}
    for q in questions:
        key = str(q.get("key", ""))
        qtype = str(q.get("type", ""))
        instructions = str(q.get("instructions", ""))
        if not key or not qtype or not instructions:
            return {}, f"Question missing key/type/instructions: {q!r}"
        if qtype in ("boolean", "noul"):
            entry: dict[str, Any] = {"type": "noul", "instructions": instructions}
            if "criteria" in q:
                entry["criteria"] = q["criteria"]
            wire[key] = entry
        elif qtype == "choice":
            criteria = q.get("criteria")
            if not isinstance(criteria, dict) or len(criteria) < 2:
                return {}, f"choice question {key!r} requires criteria dict with at least 2 options"
            wire[key] = {"type": "choice", "instructions": instructions, "criteria": criteria}
        elif qtype == "score":
            criteria = q.get("criteria")
            if not isinstance(criteria, list) or len(criteria) < 2:
                return {}, f"score question {key!r} requires criteria list with at least 2 levels"
            wire[key] = {"type": "score", "instructions": instructions, "criteria": criteria}
        else:
            return {}, f"Unsupported decision question type: {qtype!r}"
    return wire, None


def _evaluate_answer(q: dict[str, Any], ans: Any) -> dict[str, Any]:
    key = str(q["key"])
    qtype = str(q["type"])
    if not isinstance(ans, dict):
        return {"key": key, "verdict": "error", "reason": "missing or non-object answer"}
    if ans.get("type") == "refusal":
        return {"key": key, "verdict": "error", "reason": "model returned refusal", "raw": ans}

    if qtype in ("boolean", "noul"):
        raw_p = ans.get("noul")
        if not _is_number(raw_p):
            return {"key": key, "verdict": "error", "reason": "missing numeric 'noul'", "raw": ans}
        p = float(raw_p)
        pass_above = float(q.get("pass_above", 0.80))
        fail_below = float(q.get("fail_below", 0.20))
        raw_conf = ans.get("confidence")
        if raw_conf is None:
            conf = max(p, 1.0 - p)
        elif _is_number(raw_conf):
            conf = float(raw_conf)
        else:
            return {"key": key, "verdict": "error", "reason": "non-numeric 'confidence'", "raw": ans}
        if p >= pass_above:
            verdict = "pass"
        elif p <= fail_below:
            verdict = "fail"
        else:
            verdict = "uncertain"
        return {"key": key, "verdict": verdict, "probability": p, "confidence": conf, "raw": ans}

    if qtype == "choice":
        chosen = ans.get("choice")
        raw_probs = ans.get("probabilities")
        probs: dict[str, Any] = raw_probs if isinstance(raw_probs, dict) else {}
        chosen_key = str(chosen) if chosen is not None else None
        raw_p = (
            probs.get(chosen_key)
            if chosen_key is not None and chosen_key in probs
            else ans.get("confidence")
        )
        if chosen is None or not _is_number(raw_p):
            return {"key": key, "verdict": "error", "reason": "missing choice or probability", "raw": ans}
        p = float(raw_p)
        min_conf = float(q.get("min_confidence", 0.75))
        expected_raw = q.get("expected", [])
        expected = [expected_raw] if isinstance(expected_raw, str) else [str(x) for x in expected_raw]
        if p < min_conf:
            verdict = "uncertain"
        elif str(chosen) in expected:
            verdict = "pass"
        else:
            verdict = "fail"
        return {"key": key, "verdict": verdict, "choice": str(chosen), "confidence": p, "raw": ans}

    if qtype == "score":
        raw_score = ans.get("score")
        criteria = q["criteria"]
        if not _is_number(raw_score):
            return {"key": key, "verdict": "error", "reason": "missing numeric 'score'", "raw": ans}
        norm = float(raw_score) / float(len(criteria) - 1)
        raw_probs = ans.get("probabilities")
        probs = raw_probs if isinstance(raw_probs, dict) else {}
        if probs and not all(_is_number(v) for v in probs.values()):
            return {"key": key, "verdict": "error", "reason": "non-numeric score probability", "raw": ans}
        raw_conf = ans.get("confidence")
        if raw_conf is not None:
            if not _is_number(raw_conf):
                return {"key": key, "verdict": "error", "reason": "non-numeric score confidence", "raw": ans}
            conf = float(raw_conf)
        elif probs:
            conf = max(float(v) for v in probs.values())
        else:
            return {"key": key, "verdict": "error", "reason": "missing score confidence/probabilities", "raw": ans}
        pass_above = float(q.get("pass_above", 0.80))
        fail_below = float(q.get("fail_below", 0.20))
        min_conf = float(q.get("min_confidence", 0.75))
        if conf < min_conf:
            verdict = "uncertain"
        elif norm >= pass_above:
            verdict = "pass"
        elif norm <= fail_below:
            verdict = "fail"
        else:
            verdict = "uncertain"
        return {
            "key": key,
            "verdict": verdict,
            "normalized_score": norm,
            "raw_score": float(raw_score),
            "confidence": conf,
            "raw": ans,
        }

    return {"key": key, "verdict": "error", "reason": f"unknown type {qtype!r}"}


def missing_variables(cfg: dict[str, Any]) -> list[str]:
    """The environment variables without which a check with this config can only fail."""
    provider = str(cfg.get("provider", "ollama")).lower()
    needed = []
    if provider == "vertex":
        needed = [None if cfg.get("project") else "GOOGLE_CLOUD_PROJECT", cfg.get("access_token_env")]
    elif provider == "system_one":
        needed = [cfg.get("api_key_env")]
    return [str(name) for name in needed if name and not os.environ.get(str(name), "").strip()]


def provider_and_model(cfg: dict[str, Any]) -> tuple[str, str]:
    provider = str(cfg.get("provider", "ollama")).lower()
    return provider, str(cfg.get("model", _DEFAULT_MODELS.get(provider, "")))


def _resolve_request(
    cfg: dict[str, Any], state_text: str, wire_questions: dict[str, Any]
) -> tuple[str, dict[str, str], dict[str, Any]]:
    provider, model = provider_and_model(cfg)
    headers: dict[str, str] = {"Content-Type": "application/json"}

    if provider == "vertex":
        project = str(cfg.get("project") or os.environ.get("GOOGLE_CLOUD_PROJECT", "")).strip()
        if not project:
            raise RuntimeError("vertex provider requires 'project' or GOOGLE_CLOUD_PROJECT")
        location = str(cfg.get("location", "global")).strip()
        endpoint = str(cfg.get("endpoint", "")).strip()
        if not endpoint:
            host = _VERTEX_HOSTS.get(location)
            if host is None:
                raise RuntimeError(
                    f"Unsupported vertex Decisions location {location!r}; use global, us, or eu"
                )
            endpoint = f"https://{host}/v1beta1/projects/{project}/locations/{location}/decisions"
        token_env = cfg.get("access_token_env")
        if token_env:
            token = os.environ.get(str(token_env), "").strip()
            if not token:
                raise RuntimeError(f"Missing vertex access token env var {token_env!r}")
        else:
            token = _get_gcloud_access_token()
        headers["Authorization"] = f"Bearer {token}"
        headers["X-Goog-User-Project"] = project
        payload = {"model": model, "input": state_text, "questions": wire_questions}
        return endpoint, headers, payload

    if provider == "ollama":
        endpoint = str(cfg.get("endpoint", "http://localhost:11434/v1/systemone"))
        payload = {"model": model, "state": state_text, "questions": wire_questions}
        return endpoint, headers, payload

    if provider == "system_one":
        endpoint = str(cfg.get("endpoint", "")).strip()
        if not endpoint:
            raise RuntimeError("system_one provider requires explicit 'endpoint'")
        api_key_env = cfg.get("api_key_env")
        if api_key_env:
            key = os.environ.get(str(api_key_env), "").strip()
            if not key:
                raise RuntimeError(f"Missing API key env var {api_key_env!r}")
            headers["Authorization"] = f"Bearer {key}"
        if not model:
            raise RuntimeError("system_one provider requires 'model'")
        payload = {"model": model, "state": state_text, "questions": wire_questions}
        return endpoint, headers, payload

    raise RuntimeError(f"Unsupported decision_model provider: {provider!r}")


REQUEST_ERRORS = (
    RuntimeError,
    urllib.error.URLError,
    http.client.HTTPException,
    TimeoutError,
    json.JSONDecodeError,
    ValueError,
    OSError,
)


def post_decision_request(
    cfg: dict[str, Any], state_text: str, wire_questions: dict[str, Any], timeout_secs: float
) -> Any:
    endpoint, headers, payload = _resolve_request(cfg, state_text, wire_questions)
    req = urllib.request.Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout_secs) as resp:
        return json.loads(resp.read().decode("utf-8"))


def check_decision_model(check: CheckSpec, ctx: CheckContext) -> CheckResult:
    cfg = check.config
    state_fields = [str(f) for f in cfg.get("state_fields", ["prompt", "output"])]
    if "diff" in state_fields and (ctx.run.workspace or {}).get("diff_truncated"):
        return diff_truncated_result(check)
    if shows_intent(check) and not ctx.task.intent:
        # The judge would answer a question about an intent it was not shown.
        return error_result(
            check, "state_fields asks for the intent, and intent.md has no text for this task"
        )
    if "trace_summary" in state_fields:
        # The judge answers whatever it is shown, an empty summary included, so a trial
        # whose steps are missing or partly unreadable is refused here, as the trajectory
        # check refuses it.
        trace_path = ctx.run_dir / "trace.jsonl"
        if not trace_path.is_file():
            return error_result(check, "trace.jsonl is missing but state_fields asks for it")
        _, bad_lines = load_trace(trace_path)
        if bad_lines:
            return error_result(check, f"trace.jsonl has {bad_lines} unreadable line(s)")

    questions = list(cfg.get("questions", []))
    if not questions or len(questions) > 50:
        return error_result(check, "decision_model requires between 1 and 50 questions")
    wire_questions, err = _build_wire_questions(questions)
    if err is not None:
        return error_result(check, err)

    max_chars = int(cfg.get("max_state_chars", 32000))
    state_text = _build_state_text(ctx, state_fields, max_chars)

    try:
        data = post_decision_request(cfg, state_text, wire_questions, check.timeout_secs)
    except REQUEST_ERRORS as exc:
        return error_result(check, f"decision_model request failed: {exc}")

    art_path = save_check_log(
        ctx, f"{check.name}.json", json.dumps(data, indent=2, sort_keys=True) + "\n"
    )

    # Fail closed on Vertex safety blocks
    pf = data.get("prompt_feedback") if isinstance(data, dict) else None
    if isinstance(pf, dict) and pf.get("block_reason"):
        return error_result(
            check,
            f"decision_model input blocked: {pf.get('block_reason')}",
            details={"prompt_feedback": pf, "artifact": str(art_path)},
        )

    answers = data.get("answers") if isinstance(data, dict) else None
    if not isinstance(answers, dict):
        return error_result(
            check,
            "decision_model response missing 'answers' object",
            details={"artifact": str(art_path)},
        )

    per_q: dict[str, dict[str, Any]] = {}
    verdicts: list[str] = []
    confidences: list[float] = []
    for q in questions:
        k = str(q["key"])
        res_q = _evaluate_answer(q, answers.get(k))
        per_q[k] = res_q
        verdicts.append(res_q["verdict"])
        if _is_number(res_q.get("confidence")):
            confidences.append(float(res_q["confidence"]))

    if "error" in verdicts:
        combined = "error"
    elif "fail" in verdicts:
        combined = "fail"
    elif "uncertain" in verdicts:
        combined = "uncertain"
    else:
        combined = "pass"

    passed_q = sum(1 for v in verdicts if v == "pass")
    quality_score = passed_q / len(verdicts)
    metrics: dict[str, Any] = {
        "questions_passed": passed_q,
        "questions_total": len(verdicts),
    }
    if confidences:
        metrics["min_confidence"] = min(confidences)
    usage = data.get("usage") if isinstance(data, dict) else None
    if isinstance(usage, dict):
        in_tok = usage.get("input_tokens", usage.get("total_input_tokens"))
        if isinstance(in_tok, int) and not isinstance(in_tok, bool):
            metrics["judge_input_tokens"] = in_tok
        if _is_number(usage.get("cost")):
            metrics["judge_cost_usd"] = float(usage["cost"])

    return CheckResult(
        name=check.name,
        type=check.type,
        layer=check.layer,
        verdict=combined,
        score=quality_score,
        metrics=metrics,
        notes=f"{passed_q}/{len(verdicts)} questions passed ({combined})",
        details={"questions": per_q, "artifact": str(art_path)},
    )
