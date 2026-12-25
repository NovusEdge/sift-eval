"""Whether an eval is good enough to stop changing it, by the stop rule of docs/formalism.md.

Answered for one task and one config at a time, and from files alone: the saved trials, what
the batch's record says the eval was, and what `sift selfcheck` last found.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable, Sequence
from functools import cache
from pathlib import Path
from typing import Any

from sift_eval.batches import read_records
from sift_eval.cross_os import remove_folder
from sift_eval.eval_hashes import hash_eval
from sift_eval.metrics import current_grader_hash, escape_unprintable
from sift_eval.models import RunRecord, SuiteSpec, TaskSpec
from sift_eval.selfcheck_record import read_selfcheck
from sift_eval.store import discover_runs, read_grade
from sift_eval.undecided import INCOMPLETE_PREFIX, load_decisions, trial_behaviours
from sift_eval.workspace import MaterializeError, ignore_globs_of, materialize_for_grading

# The chance, over all rounds of one task and config, of stopping above the printed bound.
_ERROR_SHARE = 0.05
_LINES_SHOWN = 4
_Trials = list[tuple[Path, RunRecord]]


def undecided_bound(trials: int, round_number: int) -> float:
    """The share of further trials that may show something undecided, after `trials` that
    showed nothing. Each round is one more chance to stop by luck, so each gets a smaller
    part of the 5%, and the parts of all rounds add up to it."""
    share = _ERROR_SHARE / (round_number * (round_number + 1))
    return 1 - share ** (1 / trials)


def _without_folders(value: Any) -> Any:
    """An eval that was moved has other paths and is still the same."""
    return re.sub(r"\S*[/\\]", "", value) if isinstance(value, str) else value


def _config_as_run(snapshot: dict[str, Any]) -> dict[str, Any]:
    # A price changes what a trial cost and nothing about what the agent did.
    return {key: _without_folders(value) for key, value in snapshot.items() if key != "prices"}


def _changed_since(
    suite: SuiteSpec, grader: str, task: TaskSpec, trials: _Trials, saved: Any
) -> tuple[list[str], list[str]]:
    """What of the eval changed after the batch started, and what cannot be told."""
    changed, not_known = [], []
    now = hash_eval(suite, [task])["graders"][grader][task.name]
    try:
        then = {part: saved["graders"][grader][task.name][part] for part in now}
    except (KeyError, TypeError):
        # A batch of an older sift, or a grader that did not exist when it started.
        then = dict.fromkeys(now)
    for part, words in (("checks", "what the grader's checks read"), ("decisions", "the decisions")):
        if now[part] is None or then[part] is None:
            not_known.append(words)
        elif now[part] != then[part]:
            changed.append(words)
    _, run = trials[0]
    # The runner is given a task's own keys as well.
    for key, words in (("prompt", "the task's prompt"), ("extra", "the task's own keys")):
        if run.task_snapshot.get(key) != task.to_dict().get(key):
            changed.append(words)
    config = suite.configs.get(run.config)
    if config is None or _config_as_run(config.to_dict()) != _config_as_run(run.config_snapshot):
        changed.append(f"the config {run.config}")
    return changed, not_known


def _is_tree_of(source: str, tree_sha: str, ignore_globs: tuple[str, ...]) -> bool:
    try:
        folder = materialize_for_grading(source, tree_sha, ignore_globs, None)
    except MaterializeError:
        return False
    remove_folder(folder, ignore_errors=True)
    return True


def _has_same_workspace(
    task: TaskSpec, trials: _Trials, is_tree_of: Callable[[str, str, tuple[str, ...]], bool]
) -> bool:
    started_from = {(run.workspace or {}).get("baseline_tree_sha") for _, run in trials}
    if task.workspace is None:
        return started_from == {None}
    globs = ignore_globs_of(trials[0][1].config_snapshot)
    return all(sha and is_tree_of(task.workspace, sha, globs) for sha in started_from)


def _undecided(
    suite: SuiteSpec, grader: str, task: str, trials: _Trials
) -> tuple[list[str], list[str]]:
    """What the trials show that no decision covers, and what their records lack."""
    decisions, _ = load_decisions(suite, grader)
    shown = Counter(name for trial_dir, run in trials for name in trial_behaviours(trial_dir, run))
    gaps = {name for name in shown if name.startswith(INCOMPLETE_PREFIX)}
    undecided = {
        name
        for name in shown.keys() - gaps
        if not any(decision.covers(name, task) for decision in decisions)
    }

    def lines(names: set[str]) -> list[str]:
        most_shown_first = sorted(names, key=lambda name: (-shown[name], name))
        return [f"{name.removeprefix(INCOMPLETE_PREFIX)} ({shown[name]})" for name in most_shown_first]

    return lines(undecided), lines(gaps)


def _grading_gaps(
    suite: SuiteSpec, grader: str, task: str, trials: _Trials
) -> list[tuple[str, str]]:
    unknown = to_grade = 0
    for trial_dir, run in trials:
        grade = read_grade(trial_dir, grader)
        wanted = current_grader_hash(suite, suite.graders[grader], task, run.task_snapshot)
        if grade is None or grade.grader_hash != wanted:
            to_grade += 1
        elif grade.verdict not in ("pass", "fail"):
            unknown += 1
    found = []
    if to_grade:
        found.append(
            (
                "not_graded",
                f"no grade by the grader as it is now: {to_grade} of {len(trials)} trials; run "
                "sift grade --regrade",
            )
        )
    if unknown > suite.ready.max_unknown * len(trials):
        found.append(
            (
                "too_many_unknown",
                f"graded uncertain or error: {unknown} of {len(trials)} trials, and at most "
                f"{suite.ready.max_unknown:.0%} may be",
            )
        )
    return found


def _known_run_gaps(suite: SuiteSpec, grader: str, task: TaskSpec) -> list[tuple[str, str]]:
    now = hash_eval(suite, [task])
    checked = read_selfcheck(suite, grader).get(task.name) or {}
    wanted = {
        "sift_version": now["sift_version"],
        "checks": now["graders"][grader][task.name]["checks"],
        "known_runs": now["known_runs"][task.name],
    }
    if wanted["checks"] is None or {part: checked.get(part) for part in wanted} != wanted:
        return [("known_runs", "not checked against its known runs as it is now; run sift selfcheck")]
    counted = {name: run for name, run in checked["known"].items() if not run["suggested"]}
    found = []
    if checked["does_nothing"] != "fail":
        found.append(("known_runs", "a run that changes nothing does not fail it"))
    if not checked.get("tests_deleted_fails", True):
        found.append(("known_runs", "a run that only deletes the tests does not fail it"))
    if wrong := sorted(name for name, run in counted.items() if run["wrong"]):
        found.append(("known_runs", f"the grader is wrong on known runs: {', '.join(wrong)}"))
    if not any(run["has_to_pass"] for run in counted.values()):
        found.append(
            ("known_runs", "no confirmed known run has to pass it; add one with sift known add")
        )
    return found


def _pair(
    suite: SuiteSpec,
    grader: str,
    task: TaskSpec,
    slug: str,
    trials: _Trials,
    records: dict[str, Any],
    is_tree_of: Callable[[str, str, tuple[str, ...]], bool],
) -> dict[str, Any]:
    wanted = suite.ready.trials
    by_batch: dict[str, _Trials] = {}
    for trial_dir, run in trials:
        if run.batch_id:
            by_batch.setdefault(run.batch_id, []).append((trial_dir, run))
    missing: list[tuple[str, str]] = []
    # A batch's id starts with the time it began.
    newest = max(by_batch, default=None)
    batch = by_batch.get(newest, []) if newest else []
    if not batch:
        missing.append(("no_batch", "it has no trial that says which batch it is from"))
    else:
        record = records.get(newest) or {}
        if record.get("end") != "finished":
            how = "was stopped early" if record.get("end") else "has not finished, or was killed"
            missing.append(("batch_not_finished", f"its newest batch {newest} {how}"))
        if len(batch) < wanted:
            missing.append(
                ("too_few_trials", f"too few trials: {len(batch)} of the {wanted} its newest batch needs")
            )
        changed, not_known = _changed_since(suite, grader, task, batch, record.get("eval"))
        if changed:
            missing.append(
                ("eval_changed", f"changed since its newest batch started: {', '.join(changed)}")
            )
        if not_known:
            missing.append(
                (
                    "change_not_known",
                    f"not known whether these changed since its newest batch: {', '.join(not_known)}",
                )
            )
        undecided, gaps = _undecided(suite, grader, task.name, batch)
        if undecided:
            more = len(undecided) - _LINES_SHOWN
            rest = f" and {more} more; see sift report --undecided" if more > 0 else ""
            named = ", ".join(undecided[:_LINES_SHOWN])
            missing.append(("undecided", f"nobody has decided on {named}{rest}"))
        if gaps:
            missing.append(("incomplete", f"incomplete records: {', '.join(gaps)}"))
        missing += _grading_gaps(suite, grader, task.name, batch)
    missing += _known_run_gaps(suite, grader, task)
    # Last, and only for a pair that is ready otherwise: it copies the whole workspace.
    if not missing and not _has_same_workspace(task, batch, is_tree_of):
        missing.append(
            ("eval_changed", "changed since its newest batch started: the task's workspace")
        )
    # Every batch that was large enough was a chance to stop, whether anyone looked or not.
    rounds = sum(len(its_trials) >= wanted for its_trials in by_batch.values())
    return {
        "task": task.name,
        "config_slug": slug,
        "ready": not missing,
        "missing": [{"what": what, "says": says} for what, says in missing],
        "batch_id": newest,
        "trials": len(batch),
        "round": rounds,
        "undecided_bound": None if missing else undecided_bound(len(batch), rounds),
    }


def build_ready(
    suite: SuiteSpec,
    grader: str,
    *,
    tasks: Sequence[str] | None = None,
    configs: Sequence[str] | None = None,
) -> dict[str, Any]:
    """For each task and config with a saved trial: ready, or everything that is missing."""
    runs, _ = discover_runs(suite.runs_dir, suite.name, tasks=tasks, configs=configs)
    pairs: dict[tuple[str, str], _Trials] = {}
    for trial_dir, run in runs:
        if run.status != "infra_error" and run.task in suite.tasks:
            pairs.setdefault((run.task, run.config_slug), []).append((trial_dir, run))
    records = {
        batch_id: record["run"]
        for batch_id, _, record in read_records(suite.runs_dir / suite.name)
        # An agent can reach the file, so it can hold anything.
        if isinstance(record.get("run"), dict)
    }
    # The configs of an eval mostly share a workspace.
    is_tree_of = cache(_is_tree_of)
    return {
        "suite": suite.name,
        "grader": grader,
        "wanted": {"trials": suite.ready.trials, "max_unknown": suite.ready.max_unknown},
        "pairs": [
            _pair(suite, grader, suite.tasks[task], slug, trials, records, is_tree_of)
            for (task, slug), trials in sorted(pairs.items())
        ],
    }


def format_ready_text(report: dict[str, Any]) -> str:
    pairs = report["pairs"]
    if not pairs:
        return "No trials.\n"
    lines = []
    for pair in pairs:
        name = f"{pair['task']} / {pair['config_slug']}"
        if pair["ready"]:
            lines.append(
                f"{name}: ready. At most {pair['undecided_bound']:.0%} of further trials would "
                f"show something undecided ({pair['trials']} trials, round {pair['round']})"
            )
            continue
        lines.append(f"{name}: not ready")
        lines += [f"  - {escape_unprintable(gap['says'])}" for gap in pair["missing"]]
    ready = sum(pair["ready"] for pair in pairs)
    lines.append(f"\n{ready} of {len(pairs)} ready, by grader {report['grader']}.")
    if ready:
        lines.append(
            "Followed from the first batch on, the rule stops with a higher share than it "
            f"prints in at most {_ERROR_SHARE:.0%} of cases, for each task and config. It does "
            "not say how often a verdict is wrong."
        )
    return "\n".join(lines) + "\n"
