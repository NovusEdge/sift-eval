"""Finding the evals under a set of folders, and describing one of them.

`sift serve` and `sift mcp` are both started on such a set. Nothing here knows about
either: a failure is an exception, and each command words its own answer.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from sift_eval.metrics import build_report, current_grader_hash
from sift_eval.models import GraderSpec, RunRecord, SuiteSpec
from sift_eval.store import (
    discover_runs,
    load_suite,
    read_grade,
    read_suite_name,
    saved_trials_fingerprint,
)
from sift_eval.verdict import outcome_observers

# As `MIN_TRIALS` in the UI: with fewer graded trials a config does not lead.
_MIN_LEAD_TRIALS = 3

# What `sift init` writes for an agent to read, and what a python eval is run with.
GUIDE_FILE = "AGENTS.md"
_RUN_SCRIPT_FILE = "run_eval.py"


def creatable_folders(served_paths: Sequence[Path]) -> list[Path]:
    """The served folders a new eval can be made in. A path that is itself an eval is not
    one: nothing beneath it is ever listed."""
    return [path for path in served_paths if path.is_dir() and not _has_eval_toml(path)]


def _file_in(folder: Path, name: str) -> str | None:
    """The path of a file in an eval's folder, or None where it has none."""
    try:
        return str(folder / name) if (folder / name).is_file() else None
    except OSError:
        return None


def served_folders(paths: Sequence[Path]) -> list[Path]:
    """The paths a command was given, resolved, each one once."""
    folders = list(dict.fromkeys(Path(path).resolve() for path in paths))
    for folder in folders:
        if not folder.is_dir():
            raise FileNotFoundError(f"Not a folder: {folder}")
    return folders


@dataclass(frozen=True)
class EvalFolder:
    """A folder with an `eval.toml`, found under the served paths."""

    path: Path
    name: str | None
    """None when `eval.toml` could not be read."""
    error: str | None
    """Why the eval cannot be served by name, when it cannot."""


# What reading an eval's files or saved trials raises when one is missing, unreadable,
# malformed, or holds a value of the wrong type. One such eval must not stop the others
# from being listed.
LOAD_ERRORS = (OSError, ValueError, KeyError, TypeError, AttributeError)


class EvalNotFoundError(LookupError):
    """No eval under the served paths has this name."""


class EvalNameSharedError(ValueError):
    """Several evals have this name, so it does not say which one is meant."""


class EvalInvalidError(ValueError):
    """The eval was found and its files cannot be loaded."""


def load_eval(eval_dir: Path) -> SuiteSpec:
    try:
        return load_suite(eval_dir)
    except LOAD_ERRORS as exc:
        raise EvalInvalidError(f"Cannot load {eval_dir}: {exc}") from exc


def load_named_eval(served_paths: Sequence[Path], name: str) -> SuiteSpec:
    matches = [folder for folder in find_eval_folders(served_paths) if folder.name == name]
    if not matches:
        raise EvalNotFoundError(f"No eval named {name!r}")
    if matches[0].error is not None:
        raise EvalNameSharedError(matches[0].error)
    return load_eval(matches[0].path)


def _has_eval_toml(folder: Path) -> bool:
    try:
        return (folder / "eval.toml").is_file()
    except OSError:
        # A folder the user may not enter.
        return False


def find_eval_folders(served_paths: Sequence[Path]) -> list[EvalFolder]:
    """Every eval under the served paths: a path that is an eval, or its direct children that are.

    Looked up again on each request, so an eval added or removed while the server runs
    needs no restart. Two evals with one name cannot be told apart in a URL, so both
    carry an error.
    """
    folders: list[Path] = []
    for served in served_paths:
        if _has_eval_toml(served):
            candidates = [served]
        else:
            try:
                candidates = sorted(c for c in served.iterdir() if _has_eval_toml(c))
            except OSError:
                candidates = []
        for candidate in candidates:
            # Resolved, so that an eval reached by two paths, such as a symlink beside
            # it, is one eval and not two that share a name.
            folder = candidate.resolve()
            if folder not in folders:
                folders.append(folder)

    found: list[EvalFolder] = []
    paths_by_name: dict[str, list[Path]] = {}
    for folder in folders:
        try:
            name = read_suite_name(folder)
        except LOAD_ERRORS as exc:
            found.append(EvalFolder(folder, None, str(exc)))
            continue
        found.append(EvalFolder(folder, name, None))
        paths_by_name.setdefault(name, []).append(folder)

    for index, entry in enumerate(found):
        sharing = paths_by_name.get(entry.name or "", [])
        if len(sharing) > 1:
            listed = ", ".join(str(path) for path in sharing)
            found[index] = replace(entry, error=f"Name {entry.name!r} is shared by: {listed}")
    return sorted(found, key=lambda entry: (entry.name or "", str(entry.path)))


def evals_with_folder(served_paths: Sequence[Path], *names: str) -> list[SuiteSpec]:
    """The evals under the served paths that have one of these folders, such as `requests`.
    One that does not load is left out: what is asked of the others still has to be found."""
    found = []
    for folder in find_eval_folders(served_paths):
        if not any((folder.path / name).is_dir() for name in names):
            continue
        try:
            found.append(load_eval(folder.path))
        except (EvalInvalidError, OSError):
            continue
    return found


def _project_name(folder: Path) -> str:
    """The folder an eval belongs to: the one that holds it, or holds its `evals` folder."""
    holder = folder.parent
    return (holder.parent if holder.name == "evals" else holder).name


def _lead_config(reports: dict[str, Any], trials_by_config: Counter[str]) -> str | None:
    """The config the UI's Overview draws in the accent: the best pass rate among configs
    with enough graded trials to rely on, else among all. The rule is `leadOf` in the UI."""

    def graded(slug: str) -> int:
        counts = reports[slug]["counts"]
        return counts["pass"] + counts["fail"] + counts["uncertain"]

    reliable = [slug for slug in reports if graded(slug) >= _MIN_LEAD_TRIALS]
    rated = [
        slug for slug in reliable or reports if reports[slug]["suite_pass_rate"] is not None
    ]
    # `max` keeps the first of equals, so a tie on rate and trials goes by name.
    return max(
        sorted(rated),
        key=lambda slug: (round(reports[slug]["suite_pass_rate"], 9), trials_by_config[slug]),
        default=None,
    )


def _pass_rate_by_batch(
    runs: list[tuple[Path, RunRecord]], grader_name: str
) -> list[float]:
    """The pass rate of each batch these trials came from, oldest batch first."""
    batches: dict[str, dict[str, list[bool]]] = {}
    for trial_dir, run in sorted(runs, key=lambda item: item[1].started_at):
        if run.batch_id is None or run.status == "infra_error":
            continue
        grade = read_grade(trial_dir, grader_name)
        if grade is not None and grade.verdict in ("pass", "fail", "uncertain"):
            tasks = batches.setdefault(run.batch_id, {})
            tasks.setdefault(run.task, []).append(grade.verdict == "pass")
    return [
        sum(sum(passed) / len(passed) for passed in tasks.values()) / len(tasks)
        for tasks in batches.values()
    ]


def _lead_entry(
    slug: str, report: dict[str, Any], runs: list[tuple[Path, RunRecord]], grader_name: str
) -> dict[str, Any]:
    own = [(trial_dir, run) for trial_dir, run in runs if run.config_slug == slug]
    newest = max((run for _, run in own), key=lambda run: run.started_at)
    counts = report["counts"]
    return {
        "config": slug,
        "program": (newest.agent or {}).get("program"),
        "model": (newest.agent or {}).get("model") or newest.model,
        "pass_rate": report["suite_pass_rate"],
        "graded": counts["pass"] + counts["fail"] + counts["uncertain"],
        "stale_trials": counts["stale"],
        "batch_pass_rates": _pass_rate_by_batch(own, grader_name),
    }


def _lead_over_finished_batches(
    suite: SuiteSpec,
    grader_name: str,
    runs: list[tuple[Path, RunRecord]],
    reports: dict[str, Any],
    running: frozenset[str],
) -> dict[str, Any] | None:
    """The lead config's figures, without the batches still running: part of a batch
    compares badly with a whole one. An eval with no other batch keeps them."""
    finished = [(trial_dir, run) for trial_dir, run in runs if run.batch_id not in running]
    if len(finished) < len(runs) and any(run.batch_id is not None for _, run in finished):
        runs = finished
        reports = build_report(suite, grader_name, without_batches=running)["configs"]
    lead = _lead_config(reports, Counter(run.config_slug for _, run in runs))
    if lead is None:
        return None
    return _lead_entry(lead, reports[lead], runs, grader_name)


def _trial_figures(suite: SuiteSpec, grader_name: str, running: frozenset[str]) -> dict[str, Any]:
    """What an eval's list entry says about its saved trials. Reads every one of them."""
    runs, _ = discover_runs(suite.runs_dir, suite.name)
    trials_by_config = Counter(run.config_slug for _, run in runs)
    reports = build_report(suite, grader_name)["configs"]
    pass_rates = {}
    failed_by_task: Counter[str] = Counter()
    graded_by_task: Counter[str] = Counter()
    for slug, report in reports.items():
        counts = report["counts"]
        pass_rates[slug] = {
            "suite_pass_rate": report["suite_pass_rate"],
            "pooled_pass_rate": report["pooled_pass_rate"],
            # The trials the rates are worked out from: an errored grade is in neither.
            "graded": counts["pass"] + counts["fail"] + counts["uncertain"],
            "trials": trials_by_config[slug],
        }
        for task, tally in report["tasks"].items():
            failed_by_task[task] += tally["fail"]
            graded_by_task[task] += tally["n"]
    worst = max(
        sorted(task for task in failed_by_task if failed_by_task[task]),
        key=lambda task: (failed_by_task[task] / graded_by_task[task], failed_by_task[task]),
        default=None,
    )
    return {
        "trial_count": len(runs),
        "last_run_at": max((run.started_at for _, run in runs), default=None),
        "pass_rates": pass_rates,
        "lead": _lead_over_finished_batches(suite, grader_name, runs, reports, running),
        "worst_task": None
        if worst is None
        else {"task": worst, "failed": failed_by_task[worst], "graded": graded_by_task[worst]},
        "tasks_failing_every_time": sum(
            1 for task, graded in graded_by_task.items() if graded and failed_by_task[task] == graded
        ),
    }


# Per eval folder and grader: what the figures were read from, and the figures.
TrialFiguresCache = dict[tuple[Path, str], tuple[tuple[Any, ...], dict[str, Any]]]


def eval_list_entry(
    folder: EvalFolder, grader: str | None, figures_cache: TrialFiguresCache
) -> dict[str, Any]:
    # Imported here: they bring in pydantic, and every command imports this module.
    from sift_eval.batch_progress import running_batch_ids
    from sift_eval.proposals import list_proposals

    entry: dict[str, Any] = {
        "path": str(folder.path),
        "project": _project_name(folder.path),
        "name": folder.name,
        "error": folder.error,
        "task_count": None,
        "trial_count": None,
        "last_run_at": None,
        "grader": None,
        "pass_rates": None,
        "lead": None,
        "worst_task": None,
        "tasks_failing_every_time": None,
        "open_proposals": None,
        "guide_path": _file_in(folder.path, GUIDE_FILE),
        "run_script_path": _file_in(folder.path, _RUN_SCRIPT_FILE),
    }
    if folder.error is not None:
        return entry
    try:
        suite = load_suite(folder.path)
        grader_name = grader or suite.default_grader
        grader_spec = suite.graders.get(grader_name)
        # Which trials are stale changes with the grader and the hidden tests, with no
        # trial file touched, so their hashes are part of what the figures were read from.
        hashes = (
            tuple(
                current_grader_hash(suite, grader_spec, task, {}) for task in sorted(suite.tasks)
            )
            if grader_spec is not None
            else ()
        )
        # A batch ends, or is given up as stopped, with no trial file touched.
        running = running_batch_ids(suite.runs_dir, suite.name)
        # Taken before the trials are read: a trial saved in between makes the next
        # request read them again, never keeps figures that lack it.
        fingerprint = (
            saved_trials_fingerprint(suite.runs_dir, suite.name, grader_name),
            hashes,
            running,
        )
        cached = figures_cache.get((folder.path, grader_name))
        if cached is None or cached[0] != fingerprint:
            cached = (fingerprint, _trial_figures(suite, grader_name, running))
            figures_cache[(folder.path, grader_name)] = cached
        # Not among the cached figures: a proposal changes no trial.
        open_proposals = sum(p.state == "open" for p in list_proposals(suite)[0])
    except LOAD_ERRORS as exc:
        entry["error"] = str(exc) or type(exc).__name__
        return entry
    entry["task_count"] = len(suite.tasks)
    entry["grader"] = grader_name
    entry["open_proposals"] = open_proposals
    entry.update(cached[1])
    return entry


def eval_definition(suite: SuiteSpec) -> dict[str, Any]:
    """What the eval's files define, as opposed to what its saved trials show."""
    return {
        "name": suite.name,
        "description": suite.description,
        "default_config": suite.default_config,
        "default_grader": suite.default_grader,
        "workspace": suite.workspace,
        "configs": sorted(suite.configs),
        "tasks": [
            {
                "name": task.name,
                "prompt": task.prompt,
                "tags": list(task.tags),
                # An overlay's files enter the workspace only after the agent has exited.
                "has_hidden_tests": task.overlay is not None,
            }
            for task in suite.tasks.values()
        ],
        "graders": [
            {
                "name": grader.name,
                # In the order the grader runs them.
                "checks": [
                    {
                        "name": check.name,
                        "type": check.type,
                        "layer": check.layer,
                        "required": check.required,
                    }
                    for check in grader.checks
                ],
                "outcomes": _grader_outcomes(grader),
            }
            for grader in suite.graders.values()
        ],
    }


def _grader_outcomes(grader: GraderSpec) -> list[dict[str, Any]]:
    """The outcomes a graded verdict of this grader lists, in the same order."""
    if not grader.checks:
        return []
    declared = grader.declared_outcomes()
    observers = outcome_observers(
        [check.name for check in grader.checks], grader.outcome_of(), declared
    )
    return [
        {
            "name": name,
            "kind": declared.get(name, {}).get("kind", "wanted"),
            "unobserved": declared.get(name, {}).get("unobserved", False),
            "checks": check_names,
        }
        for name, check_names in observers.items()
    ]
