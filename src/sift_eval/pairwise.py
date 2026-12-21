from __future__ import annotations

import http.client
import json
import urllib.error
import urllib.request
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from sift_eval.checkers.decision_model import (
    _is_number,
    _resolve_request,
    _truncate_text,
)
from sift_eval.models import RunRecord, SuiteSpec, TaskSpec
from sift_eval.store import discover_runs, load_suite, read_trace_jsonl

_DEFAULT_INSTRUCTIONS = (
    "Compare Candidate 1 and Candidate 2 for solving the task prompt. "
    "Pick the better candidate based on correctness, minimality, and adherence to instructions, "
    "or choose tie if they are effectively equal."
)


def _format_candidate(
    run_dir: Path,
    run: RunRecord,
    fields: Sequence[str],
    max_chars: int,
) -> str:
    parts: list[str] = [f"Status: {run.status} (exit_code={run.exit_code})"]
    for field in fields:
        if field == "diff":
            p = run_dir / "diff.patch"
            txt = p.read_text(encoding="utf-8", errors="replace") if p.is_file() else ""
            parts.append(f"#### Diff\n{txt}")
        elif field == "output":
            p = run_dir / "output.txt"
            txt = p.read_text(encoding="utf-8", errors="replace") if p.is_file() else ""
            parts.append(f"#### Output\n{txt}")
        elif field == "trace_summary":
            events = read_trace_jsonl(run_dir / "trace.jsonl")
            lines: list[str] = []
            for e in events:
                et = e.get("type")
                if et == "tool_call":
                    lines.append(
                        f"- call {e.get('name')}({json.dumps(e.get('args', {}), sort_keys=True)})"
                    )
                elif et == "tool_result":
                    err = " [ERROR]" if e.get("is_error") else ""
                    lines.append(f"  -> {e.get('name')}{err}: {str(e.get('output', ''))[:200]}")
            parts.append("#### Trace Summary\n" + "\n".join(lines))
    return _truncate_text("\n\n".join(parts), max_chars)


def _build_pair_state(
    task: TaskSpec,
    first_dir: Path,
    first_run: RunRecord,
    second_dir: Path,
    second_run: RunRecord,
    fields: Sequence[str],
    max_state_chars: int,
) -> str:
    per_cand = max(1000, (max_state_chars - 2000) // 2)
    sections: list[str] = []
    if "prompt" in fields:
        sections.append(f"### Task Prompt\n{task.prompt}")
    if "expected" in fields and task.expected:
        sections.append(f"### Expected\n{json.dumps(task.expected, indent=2, sort_keys=True)}")
    cand_fields = [f for f in fields if f not in ("prompt", "expected")]
    sections.append(f"### Candidate 1\n{_format_candidate(first_dir, first_run, cand_fields, per_cand)}")
    sections.append(
        f"### Candidate 2\n{_format_candidate(second_dir, second_run, cand_fields, per_cand)}"
    )
    return _truncate_text("\n\n".join(sections), max_state_chars)


def _judge_once(
    cfg: dict[str, Any],
    state_text: str,
    instructions: str,
    *,
    timeout_secs: float,
) -> dict[str, Any]:
    wire_questions = {
        "winner": {
            "type": "choice",
            "instructions": instructions,
            "criteria": {
                "first": "Candidate 1 is better than Candidate 2",
                "second": "Candidate 2 is better than Candidate 1",
                "tie": "Candidate 1 and Candidate 2 are roughly equal",
            },
        }
    }
    try:
        endpoint, headers, payload = _resolve_request(cfg, state_text, wire_questions)
        req = urllib.request.Request(
            endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout_secs) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except (
        RuntimeError,
        urllib.error.URLError,
        http.client.HTTPException,
        TimeoutError,
        json.JSONDecodeError,
        ValueError,
        OSError,
    ) as exc:
        return {"error": f"request failed: {exc}"}

    if not isinstance(data, dict):
        return {"error": "non-object JSON response"}

    pf = data.get("prompt_feedback")
    if isinstance(pf, dict) and pf.get("block_reason"):
        return {"error": f"blocked by safety filter ({pf['block_reason']})"}

    answers = data.get("answers")
    if not isinstance(answers, dict) or not isinstance(answers.get("winner"), dict):
        return {"error": "missing 'answers.winner' in response"}

    ans = answers["winner"]
    if ans.get("type") == "refusal":
        return {"error": "model returned refusal", "raw": ans}

    choice = ans.get("choice")
    if choice not in ("first", "second", "tie"):
        return {"error": f"invalid choice {choice!r}", "raw": ans}

    raw_probs = ans.get("probabilities")
    probs: dict[str, Any] = raw_probs if isinstance(raw_probs, dict) else {}
    raw_conf = probs.get(choice) if choice in probs else ans.get("confidence")
    if not _is_number(raw_conf):
        return {"error": "missing numeric confidence/probability", "raw": ans}

    return {"choice": str(choice), "confidence": float(raw_conf), "raw": ans}


def _map_choice(choice: str, *, reversed_order: bool) -> str:
    if choice == "tie":
        return "tie"
    if not reversed_order:
        return "a" if choice == "first" else "b"
    return "b" if choice == "first" else "a"


def compare_pair(
    task: TaskSpec,
    trial_a_dir: Path,
    run_a: RunRecord,
    trial_b_dir: Path,
    run_b: RunRecord,
    *,
    judge_config: dict[str, Any],
    fields: Sequence[str] = ("prompt", "diff", "output"),
    instructions: str = _DEFAULT_INSTRUCTIONS,
    min_confidence: float = 0.70,
    max_state_chars: int = 32000,
    timeout_secs: float = 120.0,
) -> dict[str, Any]:
    """Compare two trials on the same task using order-swapped A/B judging."""
    fwd_state = _build_pair_state(
        task, trial_a_dir, run_a, trial_b_dir, run_b, fields, max_state_chars
    )
    rev_state = _build_pair_state(
        task, trial_b_dir, run_b, trial_a_dir, run_a, fields, max_state_chars
    )

    fwd = _judge_once(judge_config, fwd_state, instructions, timeout_secs=timeout_secs)
    rev = _judge_once(judge_config, rev_state, instructions, timeout_secs=timeout_secs)

    result: dict[str, Any] = {
        "task": task.name,
        "trial_a": run_a.trial_id,
        "trial_b": run_b.trial_id,
        "forward": fwd,
        "reverse": rev,
        "position_bias": False,
    }

    if "error" in fwd or "error" in rev:
        result["verdict"] = "error"
        result["reason"] = fwd.get("error") or rev.get("error")
        return result

    fwd_mapped = _map_choice(fwd["choice"], reversed_order=False)
    rev_mapped = _map_choice(rev["choice"], reversed_order=True)
    fwd["mapped"] = fwd_mapped
    rev["mapped"] = rev_mapped

    min_conf = min(float(fwd["confidence"]), float(rev["confidence"]))
    result["min_confidence"] = min_conf

    if min_conf < min_confidence:
        result["verdict"] = "uncertain"
        result["reason"] = f"confidence {min_conf:.2f} < {min_confidence:.2f}"
        return result

    if fwd_mapped == rev_mapped:
        result["verdict"] = fwd_mapped
        return result

    result["verdict"] = "uncertain"
    result["position_bias"] = True
    result["reason"] = f"order-swap disagreement (AB->{fwd_mapped}, BA->{rev_mapped})"
    return result


def compare_configs(
    suite_or_dir: SuiteSpec | Path,
    *,
    config_a: str,
    config_b: str,
    judge_config: dict[str, Any],
    tasks: Sequence[str] | None = None,
    fields: Sequence[str] = ("prompt", "diff", "output"),
    instructions: str = _DEFAULT_INSTRUCTIONS,
    min_confidence: float = 0.70,
    max_pairs_per_task: int | None = None,
    max_state_chars: int = 32000,
    timeout_secs: float = 120.0,
) -> dict[str, Any]:
    """Run order-swapped pairwise A/B comparisons between config_a and config_b."""
    suite = load_suite(suite_or_dir) if isinstance(suite_or_dir, Path) else suite_or_dir
    if config_a == config_b:
        raise ValueError("config_a and config_b must be different")

    discovered, _incomplete = discover_runs(
        suite.runs_dir, suite.name, tasks=tasks, configs=[config_a, config_b]
    )
    by_task_cfg: dict[tuple[str, str], list[tuple[Path, RunRecord]]] = {}
    for run_dir, rec in discovered:
        if rec.status == "infra_error":
            continue
        by_task_cfg.setdefault((rec.task, rec.config), []).append((run_dir, rec))

    for items in by_task_cfg.values():
        items.sort(key=lambda pair: pair[1].trial_id)

    task_specs = list(suite.tasks.values())
    selected_tasks = (
        [t for t in task_specs if t.name in set(tasks)] if tasks is not None else task_specs
    )

    pairs: list[dict[str, Any]] = []
    for task in selected_tasks:
        a_list = by_task_cfg.get((task.name, config_a), [])
        b_list = by_task_cfg.get((task.name, config_b), [])
        count = min(len(a_list), len(b_list))
        if max_pairs_per_task is not None:
            count = min(count, max_pairs_per_task)
        for i in range(count):
            a_dir, a_rec = a_list[i]
            b_dir, b_rec = b_list[i]
            pairs.append(
                compare_pair(
                    task,
                    a_dir,
                    a_rec,
                    b_dir,
                    b_rec,
                    judge_config=judge_config,
                    fields=fields,
                    instructions=instructions,
                    min_confidence=min_confidence,
                    max_state_chars=max_state_chars,
                    timeout_secs=timeout_secs,
                )
            )

    wins_a = sum(1 for p in pairs if p["verdict"] == "a")
    wins_b = sum(1 for p in pairs if p["verdict"] == "b")
    ties = sum(1 for p in pairs if p["verdict"] == "tie")
    uncertain = sum(1 for p in pairs if p["verdict"] == "uncertain")
    errors = sum(1 for p in pairs if p["verdict"] == "error")
    position_bias_count = sum(1 for p in pairs if p.get("position_bias"))
    decided = wins_a + wins_b + ties
    win_rate_a = (wins_a + 0.5 * ties) / decided if decided > 0 else None

    return {
        "suite": suite.name,
        "config_a": config_a,
        "config_b": config_b,
        "provider": str(judge_config.get("provider", "ollama")),
        "model": str(judge_config.get("model", "")),
        "summary": {
            "total_pairs": len(pairs),
            "wins_a": wins_a,
            "wins_b": wins_b,
            "ties": ties,
            "uncertain": uncertain,
            "errors": errors,
            "position_bias": position_bias_count,
            "win_rate_a": win_rate_a,
        },
        "pairs": pairs,
    }


def format_pairwise_text(report: dict[str, Any]) -> str:
    s = report["summary"]
    wr = f"{s['win_rate_a'] * 100:.1f}%" if s["win_rate_a"] is not None else "N/A"
    lines = [
        f"Pairwise A/B: {report['config_a']} (A) vs {report['config_b']} (B) | Suite: {report['suite']}",
        (
            f"Pairs: {s['total_pairs']} | A wins: {s['wins_a']} | B wins: {s['wins_b']} | "
            f"Ties: {s['ties']} | Uncertain: {s['uncertain']} (pos-bias: {s['position_bias']}) | "
            f"Errors: {s['errors']} | A score: {wr}"
        ),
        "",
    ]
    for p in report["pairs"]:
        reason = f" ({p['reason']})" if p.get("reason") else ""
        lines.append(
            f"  - [{p['verdict']}] {p['task']} ({p['trial_a']} vs {p['trial_b']}){reason}"
        )
    return "\n".join(lines)
