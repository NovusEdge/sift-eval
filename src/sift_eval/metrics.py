from __future__ import annotations

import json
import math
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import datetime
from itertools import combinations
from typing import Any

from sift_eval.adapters.trace_parsers import PARSER_REVISION
from sift_eval.batches import batch_names
from sift_eval.models import (
    ISOLATED_SETTINGS,
    USER_SETTINGS,
    VALID_HUMAN_VERDICTS,
    GraderSpec,
    SuiteSpec,
    TaskSpec,
)
from sift_eval.stats import clopper_pearson, fisher_exact, sign_test
from sift_eval.store import (
    compute_grader_hash,
    discover_runs,
    is_drawn,
    read_grade,
    read_human_annotations,
)

# Listing order for runs a person should look at.
_REVIEW_OUTCOMES_TO_LIST = ("disagree", "undecided", "split")

# How `sift report --compare` tests whether two configs differ.
COMPARE_MODES = ("per-task", "pooled", "none")
_INTERVAL_LEVEL = 0.95
_SEPARATION_P = 0.05


@dataclass
class GateResult:
    passed: bool
    reasons: list[str]
    config_slug: str


def pass_at_k(n: int, c: int, k: int) -> float | None:
    if k <= 0 or n < k:
        return None
    if n - c < k:
        return 1.0
    return 1.0 - (math.comb(n - c, k) / math.comb(n, k))


def pass_pow_k(n: int, c: int, k: int) -> float | None:
    if k <= 0 or n < k:
        return None
    if c < k:
        return 0.0
    return math.comb(c, k) / math.comb(n, k)


def _percentile(values: list[int], pct: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    idx = (len(ordered) - 1) * pct
    lo = math.floor(idx)
    hi = math.ceil(idx)
    if lo == hi:
        return float(ordered[lo])
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (idx - lo)


def _review_outcome(sift_verdict: str | None, human_verdicts: set[str]) -> str:
    if sift_verdict not in VALID_HUMAN_VERDICTS or not human_verdicts:
        return "not_compared"
    if len(human_verdicts) > 1:
        return "split"
    if human_verdicts == {sift_verdict}:
        return "agree"
    if "uncertain" in (sift_verdict, *human_verdicts):
        return "undecided"
    return "disagree"


# The key for trials with no batch or no experiment: those saved before sift recorded
# batches, and those run without --experiment.
UNTRACKED = "untracked"


def _new_check_tally() -> dict[str, int]:
    # `fail` counts every trial the check failed. `failed_trials` counts those of them that
    # were graded fail: a trial graded error can hold a failed check too, so only this one
    # is a share of the failed trials.
    return {"ran": 0, "fail": 0, "uncertain": 0, "error": 0, "failed_trials": 0}


def current_grader_hash(
    suite: SuiteSpec,
    grader_spec: GraderSpec,
    task_name: str,
    task_snapshot: dict[str, Any],
    *,
    version: str | None = None,
) -> str:
    """The hash a grade of this task would carry if it were made now. A saved grade with
    another hash is stale: the grader, the task's hidden tests or a part of the task file
    that a check reads changed since."""
    # A task that is gone from the eval is graded as its trials saved it.
    task = suite.tasks.get(task_name) or TaskSpec.from_snapshot(task_name, task_snapshot)
    digest, _ = compute_grader_hash(grader_spec, task=task, version=version)
    return digest


def build_report(
    suite: SuiteSpec,
    grader_name: str,
    *,
    k: int = 1,
    tasks: Sequence[str] | None = None,
    configs: Sequence[str] | None = None,
    config_slugs: Sequence[str] | None = None,
    batch: str | None = None,
    experiment: str | None = None,
    agent: str | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    compare: str = "per-task",
    without_batches: Collection[str] = (),
) -> dict[str, Any]:
    runs, incomplete_dirs = discover_runs(
        suite.runs_dir,
        suite.name,
        tasks=tasks,
        configs=configs,
        config_slugs=config_slugs,
        batch=batch,
        experiment=experiment,
        agent=agent,
        since=since,
        until=until,
    )
    runs = [(rdir, run) for rdir, run in runs if run.batch_id not in without_batches]
    grouped: dict[str, list[tuple[Any, Any, Any]]] = {}
    for rdir, run in runs:
        grade = read_grade(rdir, grader_name) if run.status != "infra_error" else None
        grouped.setdefault(run.config_slug, []).append((rdir, run, grade))

    config_reports: dict[str, Any] = {}
    uncertain_trials: list[dict[str, Any]] = []
    stale_trials: list[dict[str, Any]] = []
    review_counts = {
        "reviewed": 0,
        "agree": 0,
        "disagree": 0,
        "undecided": 0,
        "split": 0,
        "not_compared": 0,
    }
    review_trials: list[dict[str, Any]] = []

    grader_spec = suite.graders.get(grader_name)
    expected_hash_cache: dict[str, str] = {}

    def _expected_hash(task_name: str, task_snapshot: dict[str, Any]) -> str | None:
        if grader_spec is None:
            return None
        if task_name not in expected_hash_cache:
            expected_hash_cache[task_name] = current_grader_hash(
                suite, grader_spec, task_name, task_snapshot
            )
        return expected_hash_cache[task_name]

    for slug, entries in sorted(grouped.items()):
        counts = {
            "pass": 0,
            "fail": 0,
            "uncertain": 0,
            "error": 0,
            "ungraded": 0,
            "stale": 0,
            "no_steps": 0,
            "agent_error": 0,
            "infra_error": 0,
        }
        graded_verdicts = {"pass": 0, "fail": 0, "unknown": 0}
        durations: list[int] = []
        costs: list[float] = []
        passes_with_cost = 0
        read_by_an_earlier_parser = 0
        hidden_tests_in_reach = 0
        layer_checks: dict[str, dict[str, dict[str, int]]] = {}
        by_task_raw: dict[str, dict[str, int]] = {}
        check_counts: dict[str, dict[str, Any]] = {}
        agents: dict[str, dict[str, Any]] = {}
        batches: dict[str, int] = {}
        experiments: dict[str, int] = {}
        agent_settings: dict[str, int] = {}
        agent_env_sets: dict[tuple[str, ...], int] = {}

        for rdir, run, grade in entries:
            agent = agents.setdefault(
                run.agent_id,
                {
                    "program": (run.agent or {}).get("program"),
                    "version": (run.agent or {}).get("version"),
                    "model": (run.agent or {}).get("model") or run.model,
                    "trials": 0,
                },
            )
            agent["trials"] += 1
            batch_key = run.batch_id or UNTRACKED
            batches[batch_key] = batches.get(batch_key, 0) + 1
            experiment_key = run.experiment or UNTRACKED
            experiments[experiment_key] = experiments.get(experiment_key, 0) + 1
            settings_key = (run.agent or {}).get("settings")
            if settings_key not in (USER_SETTINGS, ISOLATED_SETTINGS):
                # Also a value of another type, which a hand-written run.json can hold.
                settings_key = UNTRACKED
            agent_settings[settings_key] = agent_settings.get(settings_key, 0) + 1
            hidden_tests_in_reach += run.hidden_tests_in_reach
            # A trial sift could not start ran no agent, whatever its record lists.
            if run.agent_env is not None and run.status != "infra_error":
                names = tuple(run.agent_env)
                agent_env_sets[names] = agent_env_sets.get(names, 0) + 1
            t_bucket = by_task_raw.setdefault(
                run.task,
                {"n": 0, "c": 0, "fail": 0, "uncertain": 0, "error": 0, "infra_error": 0},
            )
            expected_hash = _expected_hash(run.task, run.task_snapshot) if grade else None
            is_stale = expected_hash is not None and grade.grader_hash != expected_hash

            annotations = read_human_annotations(rdir)
            if annotations:
                reviews = [
                    {
                        "reviewer": reviewer,
                        "verdict": data["verdict"],
                        "notes": str(data.get("notes") or ""),
                    }
                    for reviewer, data in annotations.items()
                    if isinstance(data.get("verdict"), str)
                    and data["verdict"] in VALID_HUMAN_VERDICTS
                ]
                sift_verdict = grade.verdict if grade else None
                outcome = _review_outcome(sift_verdict, {r["verdict"] for r in reviews})
                review_counts["reviewed"] += 1
                review_counts[outcome] += 1
                if outcome in _REVIEW_OUTCOMES_TO_LIST:
                    review_trials.append(
                        {
                            "outcome": outcome,
                            "config_slug": slug,
                            "task": run.task,
                            "trial_id": run.trial_id,
                            "run_dir": str(rdir),
                            "sift_verdict": sift_verdict,
                            "stale": is_stale,
                            "reviews": reviews,
                        }
                    )

            if run.status == "infra_error":
                counts["infra_error"] += 1
                t_bucket["infra_error"] += 1
                continue
            if run.status == "agent_error":
                counts["agent_error"] += 1
            if not (rdir / "trace.jsonl").is_file():
                counts["no_steps"] += 1
            # stdout.txt is there only for a trial whose output sift parsed.
            if (
                run.trace_written_by != "runner"
                and (run.trace_from or {}).get("parser_revision") != PARSER_REVISION
                and (rdir / "stdout.txt").is_file()
            ):
                read_by_an_earlier_parser += 1
            durations.append(run.duration_ms)
            cost_val = (run.usage or {}).get("cost_usd")
            has_cost = isinstance(cost_val, (int, float))
            if has_cost:
                costs.append(float(cost_val))

            if grade is None:
                counts["ungraded"] += 1
                continue

            if is_stale:
                counts["stale"] += 1
                stale_trials.append(
                    {
                        "config_slug": slug,
                        "task": run.task,
                        "trial_id": run.trial_id,
                        "run_dir": str(rdir),
                        "stored_hash": grade.grader_hash,
                        "expected_hash": expected_hash,
                    }
                )

            graded = (grade.graded_verdict or {}).get("verdict")
            if graded in graded_verdicts:
                graded_verdicts[graded] += 1

            v = grade.verdict
            if v in counts:
                counts[v] += 1
            if v == "pass" and has_cost:
                passes_with_cost += 1
            if v == "error":
                t_bucket["error"] += 1
            else:
                t_bucket["n"] += 1
                if v == "pass":
                    t_bucket["c"] += 1
                elif v == "fail":
                    t_bucket["fail"] += 1
                elif v == "uncertain":
                    t_bucket["uncertain"] += 1
                    uncertain_trials.append(
                        {
                            "config_slug": slug,
                            "task": run.task,
                            "trial_id": run.trial_id,
                            "run_dir": str(rdir),
                            "checks": [c.name for c in grade.checks if c.verdict == "uncertain"],
                        }
                    )

            for chk in grade.checks:
                if chk.verdict == "skipped":
                    continue
                lmap = layer_checks.setdefault(chk.layer, {})
                cmap = lmap.setdefault(chk.name, {"pass": 0, "total": 0})
                cmap["total"] += 1
                if chk.verdict == "pass":
                    cmap["pass"] += 1
                # A check that ran after a required check had already failed the trial
                # did not decide it, so it is left out here (the layer shares include it).
                if not chk.counted:
                    continue
                by_check = check_counts.setdefault(
                    chk.name, {"layer": chk.layer, **_new_check_tally(), "tasks": {}}
                )
                by_task = by_check["tasks"].setdefault(run.task, _new_check_tally())
                for tally in (by_check, by_task):
                    tally["ran"] += 1
                    if chk.verdict in ("fail", "uncertain", "error"):
                        tally[chk.verdict] += 1
                    if chk.verdict == "fail" and grade.verdict == "fail":
                        tally["failed_trials"] += 1

        task_metrics: dict[str, Any] = {}
        task_rates: list[float] = []
        task_pass_at_k: list[float] = []
        task_pass_pow_k: list[float] = []
        total_n = 0
        total_c = 0

        for tname, tb in sorted(by_task_raw.items()):
            n = tb["n"]
            c = tb["c"]
            total_n += n
            total_c += c
            rate = (c / n) if n > 0 else None
            pk = pass_at_k(n, c, k)
            ppk = pass_pow_k(n, c, k)
            if rate is not None:
                task_rates.append(rate)
            if pk is not None:
                task_pass_at_k.append(pk)
            if ppk is not None:
                task_pass_pow_k.append(ppk)
            task_metrics[tname] = {
                "n": n,
                "c": c,
                "pass_rate": rate,
                f"pass@{k}": pk,
                f"pass^{k}": ppk,
                "fail": tb["fail"],
                "uncertain": tb["uncertain"],
                "error": tb["error"],
                "infra_error": tb["infra_error"],
            }

        suite_pass_rate = (sum(task_rates) / len(task_rates)) if task_rates else None
        pooled_pass_rate = (total_c / total_n) if total_n > 0 else None
        suite_pk = (sum(task_pass_at_k) / len(task_pass_at_k)) if task_pass_at_k else None
        suite_ppk = (sum(task_pass_pow_k) / len(task_pass_pow_k)) if task_pass_pow_k else None
        # Over the trials that have a cost only. Dividing by every pass gave half the
        # real figure for a config whose earlier trials have no cost.
        cpst = (sum(costs) / passes_with_cost) if passes_with_cost else None

        config_reports[slug] = {
            "counts": counts,
            "suite_pass_rate": suite_pass_rate,
            "pooled_pass_rate": pooled_pass_rate,
            "pass_interval": _pass_interval(total_c, total_n),
            "graded_verdicts": graded_verdicts,
            "pass_range": _pass_range(graded_verdicts),
            f"pass@{k}": suite_pk,
            f"pass^{k}": suite_ppk,
            "cpst_usd": cpst,
            # How many of the trials that ran had a cost to add up. Codex prints none.
            "cost_runs": {"reported": len(costs), "total": len(durations)},
            "duration_p50_ms": _percentile(durations, 0.50),
            "duration_p95_ms": _percentile(durations, 0.95),
            "agents": agents,
            "batches": batches,
            "experiments": experiments,
            "agent_settings": agent_settings,
            "agent_env": [
                {"names": list(names), "trials": trials}
                for names, trials in sorted(agent_env_sets.items())
            ],
            # Trials whose trace another revision of the parser wrote, or one from
            # before the revision was saved. Their counts of calls and turns can
            # differ from a newer trial's for the same output.
            "read_by_an_earlier_parser": read_by_an_earlier_parser,
            "hidden_tests_in_reach": hidden_tests_in_reach,
            "layers": {
                layer: {
                    cname: (st["pass"] / st["total"]) if st["total"] else None
                    for cname, st in sorted(cdict.items())
                }
                for layer, cdict in sorted(layer_checks.items())
            },
            "checks": check_counts,
            "tasks": task_metrics,
        }

    listed = {batch for report in config_reports.values() for batch in report["batches"]}
    return {
        "suite": suite.name,
        "batch_names": {
            batch: name
            for batch, name in sorted(batch_names(suite.runs_dir / suite.name).items())
            if batch in listed
        },
        "grader": grader_name,
        "k": k,
        "incomplete_dirs": incomplete_dirs,
        "expected_tasks": sorted(suite.tasks.keys()),
        "configs": config_reports,
        "comparisons": _comparisons(config_reports, compare),
        "all_passed": _all_passed(config_reports),
        "uncertain_trials": uncertain_trials,
        "stale_trials": stale_trials,
        "human_review": {
            "counts": review_counts,
            "trials": sorted(
                review_trials, key=lambda row: _REVIEW_OUTCOMES_TO_LIST.index(row["outcome"])
            ),
        },
    }


def _pass_interval(passes: int, trials: int) -> dict[str, float] | None:
    interval = clopper_pearson(passes, trials, _INTERVAL_LEVEL)
    if interval is None:
        return None
    return {"low": interval[0], "high": interval[1], "level": _INTERVAL_LEVEL}


def _graded_totals(config: dict[str, Any]) -> tuple[int, int]:
    """Passes and trials, counted as `pooled_pass_rate` counts them."""
    tasks = config["tasks"].values()
    return sum(t["c"] for t in tasks), sum(t["n"] for t in tasks)


def _comparisons(configs: dict[str, Any], mode: str) -> list[dict[str, Any]]:
    if mode == "none":
        return []
    compare_pair = _compare_pooled if mode == "pooled" else _compare_per_task
    rows: list[dict[str, Any]] = []
    for a, b in combinations(configs, 2):
        p_value, a_minus_b, counts = compare_pair(configs[a], configs[b])
        separated = p_value < _SEPARATION_P
        rows.append(
            {
                "a": a,
                "b": b,
                "method": mode,
                "p_value": p_value,
                "separated": separated,
                "better": (a if a_minus_b > 0 else b) if separated else None,
                **counts,
            }
        )
    return rows


def _compare_per_task(
    a: dict[str, Any], b: dict[str, Any]
) -> tuple[float, int, dict[str, int]]:
    """Sign test over the tasks both configs have graded trials on."""
    compared = a_higher = b_higher = 0
    for name, task_a in a["tasks"].items():
        task_b = b["tasks"].get(name)
        if task_b is None or not task_a["n"] or not task_b["n"]:
            continue
        compared += 1
        # Cross-multiplied: the two pass rates as whole numbers over one denominator.
        difference = task_a["c"] * task_b["n"] - task_b["c"] * task_a["n"]
        a_higher += difference > 0
        b_higher += difference < 0
    counts = {"tasks_compared": compared, "a_higher": a_higher, "b_higher": b_higher}
    return sign_test(a_higher, b_higher), a_higher - b_higher, counts


def _compare_pooled(a: dict[str, Any], b: dict[str, Any]) -> tuple[float, int, dict[str, int]]:
    """Fisher's exact test on the passes and not-passes of the two configs."""
    a_pass, a_total = _graded_totals(a)
    b_pass, b_total = _graded_totals(b)
    counts = {
        "a_pass": a_pass,
        "a_not_pass": a_total - a_pass,
        "b_pass": b_pass,
        "b_not_pass": b_total - b_pass,
    }
    difference = a_pass * b_total - b_pass * a_total
    return fisher_exact(**counts), difference, counts


def _all_passed(configs: dict[str, Any]) -> bool:
    # A trial graded error is left out of the pass rate but is not a pass, so it counts here.
    totals = [c["counts"] for c in configs.values()]
    not_passed = sum(t["fail"] + t["uncertain"] + t["error"] for t in totals)
    return not_passed == 0 and any(t["pass"] for t in totals)


def _pass_range(graded_verdicts: dict[str, int]) -> dict[str, float] | None:
    """Where the share of acceptable trials lies, given the graded verdicts of a config.

    A trial whose verdict is "unknown" may or may not be acceptable, so the share is at
    least passes / n and at most (passes + unknown) / n. The bounds cover the undecided
    trials only: the error from sampling n trials comes on top.
    """
    total = sum(graded_verdicts.values())
    if total == 0:
        return None
    passes = graded_verdicts["pass"]
    return {"low": passes / total, "high": (passes + graded_verdicts["unknown"]) / total}


def _fmt_pct(val: float | None) -> str:
    return f"{val * 100:.1f}%" if val is not None else "N/A"


def _fmt_range(pass_range: dict[str, float] | None) -> str:
    if pass_range is None:
        return "N/A"
    low, high = _fmt_pct(pass_range["low"]), _fmt_pct(pass_range["high"])
    return low if low == high else f"{low}-{high}"


def _fmt_cost(val: float | None) -> str:
    return f"${val:.4f}" if val is not None else "N/A"


def escape_unprintable(text: str) -> str:
    """Escape newlines, terminal control codes, bidi overrides and characters that are
    drawn as nothing, keeping readable non-ASCII. Two different names then never print
    alike because one holds a character that cannot be seen."""
    return "".join(
        c
        if is_drawn(c) and c not in '"\\'
        else json.dumps(c)[1:-1]
        for c in text
    )


def format_disagreements_text(report: dict[str, Any]) -> str:
    counts = report["human_review"]["counts"]
    if counts["reviewed"] == 0:
        return "No human reviews.\n"
    rows = report["human_review"]["trials"]
    if not rows:
        skipped = f"; {counts['not_compared']} not compared" if counts["not_compared"] else ""
        return f"No disagreements in {counts['reviewed']} reviewed run(s){skipped}.\n"

    lines: list[str] = []
    for row in rows:
        is_split = row["outcome"] == "split"
        human = "reviewers split" if is_split else f"human {row['reviews'][0]['verdict']}"
        comments: list[str] = []
        for review in row["reviews"]:
            reviewer = escape_unprintable(review["reviewer"])
            quoted_notes = f'"{escape_unprintable(review["notes"])}"' if review["notes"] else ""
            details = " ".join(filter(None, [review["verdict"] if is_split else "", quoted_notes]))
            comments.append(f"{reviewer}: {details}" if details else reviewer)
        fields = [
            f"sift {row['sift_verdict']}, {human}",
            row["config_slug"],
            row["task"],
            row["trial_id"],
            "; ".join(comments),
            row["run_dir"],
        ]
        if row["stale"]:
            fields.append("(stale grade)")
        lines.append("  ".join(fields))
    return "\n".join(lines) + "\n"


ReportTable = tuple[str | None, list[str], list[list[str]]]


def format_report_text(
    report: dict[str, Any], *, by_task: bool = False, markdown: bool = False
) -> str:
    lines, tables, comparison_lines = report_tables(report, by_task=by_task)
    for index, (title, headers, rows) in enumerate(tables):
        if title is not None:
            lines.append("")
            lines.append(title)
        lines.extend(_render_table(headers, rows, markdown=markdown))
        if index == 0 and comparison_lines:
            lines.append("")
            # Markdown joins bare consecutive lines into one paragraph.
            bullet = "- " if markdown else ""
            lines.extend(bullet + line for line in comparison_lines)
    return "\n".join(lines) + "\n"


def _fmt_interval(interval: dict[str, float] | None) -> str:
    if interval is None:
        return "N/A"
    return f"{interval['low'] * 100:.1f}-{_fmt_pct(interval['high'])}"


def _fmt_p(p_value: float) -> str:
    if p_value < 0.001:
        return "p<0.001"
    return f"p={p_value:.2f}" if p_value >= 0.1 else f"p={p_value:.3f}"


def _comparison_line(row: dict[str, Any]) -> str:
    a, b, better = row["a"], row["b"], row["better"]
    winner, loser = (b, a) if better == b else (a, b)
    side, other = ("b", "a") if better == b else ("a", "b")
    if row["method"] == "per-task":
        differing = row["a_higher"] + row["b_higher"]
        if better is None:
            detail = f"{differing} of {row['tasks_compared']} tasks differ"
        else:
            detail = f"{row[f'{side}_higher']} of {differing} differing tasks"
        method = "per task"
    else:
        first, second = (
            f"{row[f'{x}_pass']} of {row[f'{x}_pass'] + row[f'{x}_not_pass']}"
            for x in (side, other)
        )
        detail = f"{first} against {second} passed"
        method = "pooled"
    if better is None:
        verdict = f"{a} vs {b}: these trials cannot separate them"
    else:
        verdict = f"{winner} passes more than {loser}"
    return f"{verdict} ({method}: {detail}, {_fmt_p(row['p_value'])})"


def report_tables(
    report: dict[str, Any], *, by_task: bool = False
) -> tuple[list[str], list[ReportTable], list[str]]:
    """The report as preamble lines, (title, headers, rows) tables and the lines that
    follow the first table, for any renderer."""
    k = int(report["k"])
    lines: list[str] = [
        f"Suite: {report['suite']} | Grader: {report['grader']} | k={k}",
    ]
    if report.get("incomplete_dirs"):
        lines.append(f"Warning: {report['incomplete_dirs']} incomplete run dir(s) ignored")
    total_stale = sum(c["counts"].get("stale", 0) for c in report.get("configs", {}).values())
    total_ungraded = sum(c["counts"].get("ungraded", 0) for c in report.get("configs", {}).values())
    if total_stale > 0:
        lines.append(
            f"Warning: {total_stale} stale grade(s) detected (grader hash mismatch; run with --regrade)"
        )
    if total_ungraded > 0:
        lines.append(
            f"Warning: {total_ungraded} ungraded run(s) excluded from pass rates"
        )
    total_no_steps = sum(c["counts"].get("no_steps", 0) for c in report.get("configs", {}).values())
    if total_no_steps > 0:
        lines.append(f"Note: {total_no_steps} run(s) have no recorded steps (no trace.jsonl)")
    total_user_settings = sum(
        c.get("agent_settings", {}).get(USER_SETTINGS, 0) for c in report.get("configs", {}).values()
    )
    if total_user_settings > 0:
        lines.append(
            f"Note: {total_user_settings} run(s) started the agent with the agent settings of "
            'the home folder it ran in (agent_settings = "isolated" in a config keeps them out)'
        )
    total_in_reach = sum(
        c.get("hidden_tests_in_reach", 0) for c in report.get("configs", {}).values()
    )
    if total_in_reach > 0:
        lines.append(
            f"Note: {total_in_reach} run(s) had no sandbox, so the agent could open the task's "
            "hidden tests (--json counts them per config)"
        )
    agent_env_sets = {
        tuple(entry["names"])
        for c in report.get("configs", {}).values()
        for entry in c.get("agent_env", [])
    }
    if len(agent_env_sets) > 1:
        lines.append(
            f"Note: the trials ran with {len(agent_env_sets)} different sets of agent-program "
            "variables (CLAUDE*, ANTHROPIC_*, CODEX_*, OPENAI_*), which can change how an "
            "agent behaves; `sift inspect` lists a trial's and --json lists them per config"
        )
    for batch_id, name in report.get("batch_names", {}).items():
        lines.append(f"Batch {batch_id}: {name}")
    for slug, c in report.get("configs", {}).items():
        cost_runs = c.get("cost_runs", {"reported": 0, "total": 0})
        if cost_runs["reported"] < cost_runs["total"]:
            consequence = "CPST counts only those" if cost_runs["reported"] else "its CPST is N/A"
            lines.append(
                f"Note: {slug} has a cost for {cost_runs['reported']} of "
                f"{cost_runs['total']} run(s), so {consequence}"
            )
        if c.get("read_by_an_earlier_parser"):
            lines.append(
                f"Note: {slug} has {c['read_by_an_earlier_parser']} trial(s) whose trace an "
                "earlier parser wrote, so their tool calls and turns may be counted "
                "differently; `sift reparse` reads them again"
            )
    if report.get("all_passed"):
        lines.append("Note: every graded trial passed, so these tasks separate nothing")
    review_counts = report["human_review"]["counts"]
    if review_counts["reviewed"] > 0:
        summary = " | ".join(
            f"{review_counts[name]} {name}"
            for name in ("reviewed", "agree", "disagree", "undecided", "split")
        )
        if review_counts["not_compared"]:
            summary += f" | {review_counts['not_compared']} not compared"
        lines.append(f"Human review: {summary}")
    lines.append("")

    headers = [
        "Config",
        "Suite Pass",
        "Pooled",
        "95% CI",
        "Range",
        f"pass@{k}",
        f"pass^{k}",
        "P/F/U/E",
        "AgentErr",
        "InfraErr",
        "CPST",
        "p50ms",
    ]
    rows: list[list[str]] = []
    for slug, c in report["configs"].items():
        ct = c["counts"]
        rows.append(
            [
                slug,
                _fmt_pct(c["suite_pass_rate"]),
                _fmt_pct(c["pooled_pass_rate"]),
                _fmt_interval(c.get("pass_interval")),
                _fmt_range(c.get("pass_range")),
                _fmt_pct(c[f"pass@{k}"]),
                _fmt_pct(c[f"pass^{k}"]),
                f"{ct['pass']}/{ct['fail']}/{ct['uncertain']}/{ct['error']}",
                str(ct["agent_error"]),
                str(ct["infra_error"]),
                _fmt_cost(c["cpst_usd"]),
                f"{c['duration_p50_ms']:.0f}" if c["duration_p50_ms"] is not None else "N/A",
            ]
        )

    tables: list[ReportTable] = [(None, headers, rows)]

    if by_task:
        for slug, c in report["configs"].items():
            t_headers = ["Task", "c/n", "Pass%", f"pass@{k}", f"pass^{k}", "U", "E", "Infra"]
            t_rows = [
                [
                    tname,
                    f"{tm['c']}/{tm['n']}",
                    _fmt_pct(tm["pass_rate"]),
                    _fmt_pct(tm[f"pass@{k}"]),
                    _fmt_pct(tm[f"pass^{k}"]),
                    str(tm["uncertain"]),
                    str(tm["error"]),
                    str(tm["infra_error"]),
                ]
                for tname, tm in c["tasks"].items()
            ]
            tables.append((f"Per-task breakdown ({slug}):", t_headers, t_rows))

    comparison_lines = [_comparison_line(row) for row in report.get("comparisons", [])]
    return lines, tables, comparison_lines


def _render_table(headers: list[str], rows: list[list[str]], *, markdown: bool) -> list[str]:
    widths = [
        max(len(h), *(len(r[i]) for r in rows)) if rows else len(h)
        for i, h in enumerate(headers)
    ]
    if markdown:
        out = [
            "| " + " | ".join(h.ljust(widths[i]) for i, h in enumerate(headers)) + " |",
            "| " + " | ".join("-" * widths[i] for i in range(len(headers))) + " |",
        ]
        for r in rows:
            out.append("| " + " | ".join(r[i].ljust(widths[i]) for i in range(len(headers))) + " |")
        return out
    out = [
        "  ".join(h.ljust(widths[i]) for i, h in enumerate(headers)),
        "  ".join("-" * widths[i] for i in range(len(headers))),
    ]
    for r in rows:
        out.append("  ".join(r[i].ljust(widths[i]) for i in range(len(headers))))
    return out


def evaluate_gate(
    report: dict[str, Any],
    *,
    config_slug: str | None = None,
    min_trials: int = 1,
    min_pass_rate: float | None = None,
    min_pass_all_k: float | None = None,
    k: int = 1,
    allow_uncertain: int = 0,
    allow_ungraded: int = 0,
    allow_stale: int = 0,
    max_infra_errors: int = 0,
    baseline: dict[str, Any] | str | None = None,
    max_regression: float = 0.05,
    min_regression_trials: int = 3,
    require_sandbox: bool = False,
) -> GateResult:
    configs = report.get("configs", {})
    if config_slug is None:
        if len(configs) != 1:
            return GateResult(
                passed=False,
                reasons=[f"Specify --config; report contains {len(configs)} configs: {sorted(configs)}"],
                config_slug="",
            )
        config_slug = next(iter(configs))

    if config_slug not in configs:
        return GateResult(
            passed=False,
            reasons=[f"Config {config_slug!r} not found in report"],
            config_slug=config_slug,
        )

    cand = configs[config_slug]
    ct = cand["counts"]
    reasons: list[str] = []

    expected_tasks = report.get("expected_tasks") or list(cand["tasks"].keys())
    for tname in expected_tasks:
        tm = cand["tasks"].get(tname)
        n = tm["n"] if tm else 0
        if n < min_trials:
            reasons.append(f"task {tname!r} has {n} graded runs (min_trials={min_trials})")

    if ct["error"] > 0:
        reasons.append(f"{ct['error']} grade error verdict(s) present (must be 0)")
    if ct["infra_error"] > max_infra_errors:
        reasons.append(
            f"{ct['infra_error']} infra_error run(s) exceed max_infra_errors={max_infra_errors}"
        )
    if ct["uncertain"] > allow_uncertain:
        reasons.append(
            f"{ct['uncertain']} uncertain grade(s) exceed allow_uncertain={allow_uncertain}"
        )
    if ct.get("ungraded", 0) > allow_ungraded:
        reasons.append(
            f"{ct.get('ungraded', 0)} ungraded run(s) exceed allow_ungraded={allow_ungraded}"
        )
    if ct.get("stale", 0) > allow_stale:
        reasons.append(
            f"{ct.get('stale', 0)} stale grade(s) exceed allow_stale={allow_stale}"
        )
    if require_sandbox and cand["hidden_tests_in_reach"]:
        reasons.append(
            f"{cand['hidden_tests_in_reach']} trial(s) of tasks with hidden tests ran without "
            "a sandbox, where the agent could open them (require_sandbox)"
        )

    if min_pass_rate is not None:
        spr = cand["suite_pass_rate"]
        if spr is None or spr < min_pass_rate:
            reasons.append(
                f"suite_pass_rate={_fmt_pct(spr)} < min_pass_rate={_fmt_pct(min_pass_rate)}"
            )

    if min_pass_all_k is not None:
        ppk = cand.get(f"pass^{k}")
        if ppk is None or ppk < min_pass_all_k:
            reasons.append(f"pass^{k}={_fmt_pct(ppk)} < min_pass_all_k={_fmt_pct(min_pass_all_k)}")

    base_cfg: dict[str, Any] | None = None
    if isinstance(baseline, str):
        base_cfg = configs.get(baseline)
        if base_cfg is None:
            reasons.append(f"baseline config {baseline!r} not found in report")
    elif isinstance(baseline, dict):
        b_configs = baseline.get("configs", {})
        if config_slug in b_configs:
            base_cfg = b_configs[config_slug]
        elif len(b_configs) == 1:
            base_cfg = next(iter(b_configs.values()))
        else:
            reasons.append("baseline report has multiple configs and none match candidate slug")

    if base_cfg is not None:
        b_rate = base_cfg.get("suite_pass_rate")
        c_rate = cand.get("suite_pass_rate")
        if b_rate is not None and c_rate is not None:
            drop = b_rate - c_rate
            if drop > max_regression + 1e-12:
                reasons.append(
                    f"suite_pass_rate regressed by {drop * 100:.1f}pp "
                    f"({_fmt_pct(b_rate)} -> {_fmt_pct(c_rate)}, max_regression={max_regression * 100:.1f}pp)"
                )
        for tname, btm in base_cfg.get("tasks", {}).items():
            ctm = cand["tasks"].get(tname)
            if ctm is None:
                continue
            if (
                btm["n"] >= min_regression_trials
                and ctm["n"] >= min_regression_trials
                and btm["c"] == btm["n"]
                and ctm["c"] == 0
            ):
                reasons.append(
                    f"task {tname!r} regressed from 100% ({btm['c']}/{btm['n']}) to 0% (0/{ctm['n']})"
                )

    return GateResult(passed=not reasons, reasons=reasons, config_slug=config_slug)
