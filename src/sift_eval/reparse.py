"""Read saved trials again with the current parser.

A parser fix changes what a trace says about the same output: one fix halved the tool
calls counted for Codex. Trials saved before it keep the old numbers until their
`stdout.txt`, what the agent program printed, is parsed again.
"""

from __future__ import annotations

import json
import os
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from sift_eval.adapters.trace_parsers import (
    KNOWN_PARSERS,
    PARSER_REVISION,
    parse_agent_output,
    resolve_parser,
)
from sift_eval.models import RunRecord, SuiteSpec
from sift_eval.runner import trace_origin, usage_with_cost
from sift_eval.store import (
    atomic_write_json,
    discover_runs,
    load_json,
    read_trace_jsonl,
    trial_grades_lock,
    write_trace_jsonl,
)

# Put before a grade's hash once its trial's trace or usage was rewritten. No grader
# has this hash, so every reader of grades (`sift grade`, the report, the review
# server) calls the grade stale, and `sift grade --regrade` replaces it.
# ponytail: marks the grade file; a hash of the trace in the grade would also catch a
# trace changed by hand, at the price of a new field in every reader.
GRADED_BEFORE_REPARSE = "before-reparse:"


def reparse_suite(
    suite: SuiteSpec,
    *,
    tasks: Sequence[str] | None = None,
    configs: Sequence[str] | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Write trace.jsonl and the usage of the eval's saved trials again from stdout.txt.

    A trial whose trace or usage comes out different keeps its old trace beside the new
    one and has its grades marked stale. With `dry_run` nothing is written.
    """
    runs, _ = discover_runs(suite.runs_dir, suite.name, tasks=tasks, configs=configs)
    trials = [_reparse_trial(run_dir, run, dry_run=dry_run) for run_dir, run in runs]
    counts = Counter(trial["result"] for trial in trials)
    return {
        "dry_run": dry_run,
        "parser_revision": PARSER_REVISION,
        "counts": {result: counts.get(result, 0) for result in ("rewritten", "unchanged", "skipped")},
        "trials": trials,
    }


def _parser_of(run: RunRecord) -> str:
    saved = (run.trace_from or {}).get("parser")
    if saved in KNOWN_PARSERS:
        return saved
    return resolve_parser(str(run.config_snapshot.get("trace_parser", "auto")), run.agent)


def _reparse_trial(run_dir: Path, run: RunRecord, *, dry_run: bool) -> dict[str, Any]:
    row: dict[str, Any] = {
        "task": run.task,
        "config_slug": run.config_slug,
        "trial_id": run.trial_id,
    }
    stdout_file = run_dir / "stdout.txt"
    parser = _parser_of(run)
    reason = None
    if run.trace_written_by == "runner":
        reason = "its runner wrote the trace"
    elif not stdout_file.is_file():
        reason = "it has no stdout.txt: sift did not parse its output"
    elif parser not in KNOWN_PARSERS:
        reason = "no parser is known for its agent program"
    if reason is None:
        _, events, usage, warnings = parse_agent_output(
            parser, stdout_file.read_text(encoding="utf-8")
        )
        if warnings and not events:
            reason = f"the {parser} parser could not read its stdout.txt"
    if reason is not None:
        return {**row, "result": "skipped", "reason": reason}

    # As the trace file gives them back, so that the two compare equal when they are.
    events = json.loads(json.dumps(events))
    usage, _ = usage_with_cost(
        usage,
        run.config_snapshot.get("prices") or {},
        config_model=run.config_snapshot.get("model"),
        trial_model=run.model,
    )
    trace_file = run_dir / "trace.jsonl"
    try:
        saved_events = read_trace_jsonl(trace_file) if trace_file.is_file() else None
    except (OSError, ValueError):
        saved_events = None
    changed = saved_events != events or run.usage != usage
    origin = trace_origin(parser)
    row.update(
        result="rewritten" if changed else "unchanged",
        events_before=None if saved_events is None else len(saved_events),
        events_after=len(events),
    )
    if dry_run or (not changed and run.trace_from == origin):
        return row

    # The lock a grading holds: a check must not read half of a rewritten trial.
    with trial_grades_lock(run_dir):
        if changed:
            if os.path.lexists(trace_file):
                row["kept_as"] = _kept_beside(trace_file).name
            write_trace_jsonl(trace_file, events)
            _mark_grades_stale(run_dir)
        # The saved record as it is on disk, so that a field this version of sift does
        # not know stays in it.
        record = load_json(run_dir / "run.json")
        record.update(usage=usage, trace_from=origin, trace_written_by="sift")
        atomic_write_json(run_dir / "run.json", record)
    return row


def _kept_beside(trace_file: Path) -> Path:
    kept_as = trace_file.with_name(f"{trace_file.name}.before-reparse")
    taken = 1
    while os.path.lexists(kept_as):
        taken += 1
        kept_as = trace_file.with_name(f"{trace_file.name}.before-reparse.{taken}")
    trace_file.rename(kept_as)
    return kept_as


def _mark_grades_stale(run_dir: Path) -> None:
    for grade_file in sorted((run_dir / "grades").glob("*/grade.json")):
        # `_human` holds reviews, which have no hash and stay what the person wrote.
        if grade_file.parent.name.startswith(("_", ".")) or grade_file.is_symlink():
            continue
        try:
            grade = load_json(grade_file)
        except (OSError, ValueError):
            continue
        grader_hash = grade.get("grader_hash") if isinstance(grade, dict) else None
        if isinstance(grader_hash, str) and not grader_hash.startswith(GRADED_BEFORE_REPARSE):
            grade["grader_hash"] = GRADED_BEFORE_REPARSE + grader_hash
            atomic_write_json(grade_file, grade)
