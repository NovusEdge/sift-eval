"""The behaviours of saved trials that no decision covers.

A behaviour is a tool the agent called (`tool:<name>`) or a file it changed
(`file:<path>`). A person decides each one in `<suite>/decisions/<grader>.toml`, as read
by a named check or as ignored. sift never works a decision out from a check's settings:
if it did, one check that lists every tool would empty the list with nobody deciding.
"""

from __future__ import annotations

import json
import re
import tomllib
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from sift_eval.metrics import escape_unprintable
from sift_eval.models import DEFAULT_IGNORE_GLOBS, RunRecord, SuiteSpec
from sift_eval.patch import patch_files, read_patch
from sift_eval.store import discover_runs, load_trace, read_grade

INCOMPLETE_PREFIX = "incomplete record: "


_DECISION_KEYS = {"behaviour", "check", "ignored", "tasks"}


@lru_cache(maxsize=None)
def _pattern_regex(pattern: str) -> re.Pattern[str]:
    """`**` matches anything, `*` and `?` stay inside one path segment, the rest is literal.

    Narrower than fnmatch on purpose: a pattern that covers more than it reads as hides
    behaviours, so `src/*.py` must not reach `src/auth/secret.py` and `[id]` is no character class.
    """
    wildcards = {"**": ".*", "*": "[^/]*", "?": "[^/]"}
    parts = re.split(r"(\*\*|\*|\?)", pattern)
    return re.compile("".join(wildcards.get(part) or re.escape(part) for part in parts), re.DOTALL)


@dataclass(frozen=True)
class Decision:
    behaviour: str
    check: str | None
    tasks: tuple[str, ...]

    def covers(self, behaviour: str, task: str) -> bool:
        in_scope = not self.tasks or task in self.tasks
        return in_scope and _pattern_regex(self.behaviour).fullmatch(behaviour) is not None


class DecisionsFileError(ValueError):
    """A decisions file that cannot be used as written. The message names the file."""


def decisions_path(suite: SuiteSpec, grader_name: str) -> Path:
    return suite.root_dir / "decisions" / f"{grader_name}.toml"


def load_decisions(suite: SuiteSpec, grader_name: str) -> tuple[list[Decision], list[Decision]]:
    """The file's decisions, and apart from them the ones whose check the grader lacks.

    A behaviour was decided as read by its check, so without the check that entry decides
    nothing. It is set aside, not refused: another entry may still cover the behaviour.
    """
    path = decisions_path(suite, grader_name)
    if not path.is_file():
        return [], []
    grader = suite.graders.get(grader_name)
    check_names = {check.name for check in grader.checks} if grader else set()
    try:
        entries = tomllib.loads(path.read_text(encoding="utf-8")).get("decisions", [])
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        raise DecisionsFileError(f"{path}: {exc}") from exc
    if not isinstance(entries, list):
        raise DecisionsFileError(f"{path}: 'decisions' must be a list of tables")

    decisions: list[Decision] = []
    stale: list[Decision] = []
    for number, entry in enumerate(entries, 1):
        where = f"{path}: decision {number}"
        behaviour = entry.get("behaviour") if isinstance(entry, dict) else None
        if not isinstance(behaviour, str) or not behaviour:
            raise DecisionsFileError(f"{where} needs a 'behaviour' such as \"tool:Bash\" or \"file:src/**\"")
        where = f"{where} ({behaviour})"
        # A misspelled key such as `task` would otherwise widen the entry to every task.
        unknown_keys = sorted(set(entry) - _DECISION_KEYS)
        if unknown_keys:
            raise DecisionsFileError(f"{where} has unknown key(s): {', '.join(unknown_keys)}")
        check = entry.get("check")
        ignored = entry.get("ignored", False)
        if not isinstance(ignored, bool) or not isinstance(check, str | None):
            raise DecisionsFileError(f"{where} needs 'ignored' as true or false and 'check' as a name")
        if (check is None) == (not ignored):
            raise DecisionsFileError(f"{where} needs either check = \"<name>\" or ignored = true")
        tasks = entry.get("tasks")
        if tasks is not None:
            is_name_list = isinstance(tasks, list) and all(isinstance(t, str) for t in tasks)
            if not is_name_list or not tasks:
                raise DecisionsFileError(f"{where} needs 'tasks' as a non-empty list of task names")
            unknown_tasks = sorted(set(tasks) - set(suite.tasks))
            if unknown_tasks:
                raise DecisionsFileError(f"{where} names unknown task(s): {', '.join(unknown_tasks)}")
        decision = Decision(behaviour=behaviour, check=check, tasks=tuple(tasks or ()))
        is_stale = check is not None and check not in check_names
        (stale if is_stale else decisions).append(decision)
    return decisions, stale


def record_gaps(trial_dir: Path, run: RunRecord) -> list[str]:
    """Ways a trial's record is incomplete that show without reading its trace.

    Two more need the trace read and are found only by `trial_behaviours`: an unreadable
    line in it, and a tool call without a name.
    """
    gaps: list[str] = []
    if not (trial_dir / "trace.jsonl").is_file():
        gaps.append("no steps recorded")
    if run.timed_out:
        # The trace parsers drop a line cut off by the kill, so the trace can look whole.
        gaps.append("run stopped at its timeout")
    workspace = run.workspace or {}
    if workspace.get("diff_truncated"):
        gaps.append("diff truncated")
    # Trials saved before the flag existed carry only the error text.
    if workspace.get("diff_capture_failed") or "diff capture failed" in (run.error or ""):
        gaps.append("diff capture failed")
    if workspace.get("ignored_paths_count"):
        gaps.append("files left out of the diff by a .gitignore")
    if workspace.get("uncaptured_paths_count"):
        gaps.append("files git could not record")
    return gaps


def trial_behaviours(trial_dir: Path, run: RunRecord) -> set[str]:
    """What one trial shows. An incomplete record adds a behaviour no decision can cover,
    because the missing part could hold anything."""
    behaviours = {INCOMPLETE_PREFIX + gap for gap in record_gaps(trial_dir, run)}
    events, bad_lines = load_trace(trial_dir / "trace.jsonl")
    if bad_lines:
        behaviours.add(INCOMPLETE_PREFIX + "unreadable line in trace.jsonl")
    for event in events:
        if event.get("type") != "tool_call":
            continue
        name = str(event.get("name") or "")
        behaviours.add(f"tool:{name}" if name else INCOMPLETE_PREFIX + "tool call without a name")

    workspace = run.workspace or {}
    changed = workspace.get("changed_files") or {}
    for kind in ("added", "modified", "deleted"):
        behaviours.update(f"file:{path}" for path in changed.get(kind, []))
    return behaviours


UNGRADED = "ungraded"
_VERDICTS = ("pass", "fail", "uncertain", "error", UNGRADED)


def _trial_verdict(trial_dir: Path, grader_name: str) -> str:
    grade = read_grade(trial_dir, grader_name)
    return grade.verdict if grade is not None else UNGRADED


# A tool's arguments can be a whole file and a changed line a whole minified bundle, and
# evidence is read as a sample, so each part is cut to what fits on a screen.
_EVIDENCE_CALLS_PER_TRIAL = 3
_EVIDENCE_ARGS_CHARS = 2000
_EVIDENCE_DIFF_LINES = 20
_EVIDENCE_LINE_CHARS = 400


def _tool_call_evidence(trial_dir: Path, tool_name: str) -> dict[str, Any]:
    events, _ = load_trace(trial_dir / "trace.jsonl")
    calls = [
        event
        for event in events
        if event.get("type") == "tool_call" and str(event.get("name") or "") == tool_name
    ]
    shown: list[dict[str, Any]] = []
    for event in calls[:_EVIDENCE_CALLS_PER_TRIAL]:
        args_json = json.dumps(event.get("args"), ensure_ascii=False)
        turn = event.get("turn")
        shown.append(
            {
                "name": tool_name,
                # The runner's parser writes a count; anything else came from elsewhere.
                "turn": turn if type(turn) is int else None,
                "args_json": args_json[:_EVIDENCE_ARGS_CHARS],
                "truncated": len(args_json) > _EVIDENCE_ARGS_CHARS,
            }
        )
    return {"call_count": len(calls), "calls": shown}


def _file_diff_evidence(trial_dir: Path, path: str) -> dict[str, Any] | None:
    """The start of a file's change in the saved patch, or None when the patch lacks it.

    A patch cut off at the config's `max_diff_bytes` can lack the file or hold part of
    it, and the line counts cover only what was saved.
    """
    patch_path = trial_dir / "diff.patch"
    if not patch_path.is_file():
        return None
    # A renamed file is listed as its old path deleted and its new path added, and is
    # found under either. A file swapped for a symlink is two changes of one path.
    changes = patch_files(read_patch(patch_path), only_paths={path})
    if not changes:
        return None
    hunk_text = "\n".join(change.hunk_text for change in changes if change.hunk_text)
    lines = hunk_text.split("\n", _EVIDENCE_DIFF_LINES) if hunk_text else []
    shown = lines[:_EVIDENCE_DIFF_LINES]
    return {
        "lines": [line[:_EVIDENCE_LINE_CHARS] for line in shown],
        "truncated": len(lines) > len(shown)
        or any(len(line) > _EVIDENCE_LINE_CHARS for line in shown),
        "added": sum(change.added for change in changes),
        "removed": sum(change.removed for change in changes),
        "binary": any(change.is_binary for change in changes),
        "renamed_from": next((c.renamed_from for c in changes if c.renamed_from), None),
    }


def behaviour_evidence(
    suite: SuiteSpec,
    grader_name: str,
    task: str,
    behaviour: str,
    *,
    limit: int,
    configs: Sequence[str] | None = None,
    config_slugs: Sequence[str] | None = None,
    batch: str | None = None,
    experiment: str | None = None,
    agent: str | None = None,
) -> dict[str, Any]:
    """The newest trials of a task that show a behaviour, with what each shows of it.

    A tool's trials carry some of its calls, a file's the start of its diff. Whether a
    decision covers the behaviour plays no part, so a decided one can be looked at again.
    """
    runs, _ = discover_runs(
        suite.runs_dir,
        suite.name,
        tasks=[task],
        configs=configs,
        config_slugs=config_slugs,
        batch=batch,
        experiment=experiment,
        agent=agent,
    )
    showing = [
        (trial_dir, run)
        for trial_dir, run in runs
        if run.status != "infra_error" and behaviour in trial_behaviours(trial_dir, run)
    ]
    showing.sort(key=lambda trial: (trial[1].started_at, trial[1].trial_id), reverse=True)

    kind, _, subject = behaviour.partition(":")
    trials: list[dict[str, Any]] = []
    for trial_dir, run in showing[:limit]:
        trial: dict[str, Any] = {
            "config_slug": run.config_slug,
            "trial_id": run.trial_id,
            "started_at": run.started_at,
            "verdict": _trial_verdict(trial_dir, grader_name),
            "record_gaps": record_gaps(trial_dir, run),
        }
        if kind == "tool":
            trial.update(_tool_call_evidence(trial_dir, subject))
        elif kind == "file":
            trial["diff"] = _file_diff_evidence(trial_dir, subject)
        trials.append(trial)
    return {
        "task": task,
        "behaviour": behaviour,
        "grader": grader_name,
        "trial_count": len(showing),
        "trials": trials,
    }


def build_undecided(
    suite: SuiteSpec,
    grader_name: str,
    *,
    tasks: Sequence[str] | None = None,
    configs: Sequence[str] | None = None,
    config_slugs: Sequence[str] | None = None,
    batch: str | None = None,
    experiment: str | None = None,
    agent: str | None = None,
    with_verdicts: bool = False,
) -> dict[str, Any]:
    """The undecided list per task.

    `with_verdicts` adds, to each task and each of its lines, how the trials counted there
    were graded, so a line can be set against its task: 3 of the 4 trials that call a tool
    failing means little until the task as a whole is seen to fail 3 in 20.
    """
    decisions, stale_decisions = load_decisions(suite, grader_name)
    runs, incomplete_dirs = discover_runs(
        suite.runs_dir,
        suite.name,
        tasks=tasks,
        configs=configs,
        config_slugs=config_slugs,
        batch=batch,
        experiment=experiment,
        agent=agent,
    )

    # Per task, the verdict of each trial, and of each trial that shows an undecided behaviour.
    task_verdicts: dict[str, list[str]] = {}
    undecided_verdicts: dict[str, dict[str, list[str]]] = {}
    used_decisions: set[Decision] = set()
    custom_ignore_globs: set[str] = set()
    for trial_dir, run in runs:
        if run.status == "infra_error":
            continue
        verdict = _trial_verdict(trial_dir, grader_name) if with_verdicts else UNGRADED
        task_verdicts.setdefault(run.task, []).append(verdict)
        behaviour_verdicts = undecided_verdicts.setdefault(run.task, {})
        custom_ignore_globs.update(
            set(run.config_snapshot.get("ignore_globs", ())) - set(DEFAULT_IGNORE_GLOBS)
        )
        for behaviour in trial_behaviours(trial_dir, run):
            covering = (
                []
                if behaviour.startswith(INCOMPLETE_PREFIX)
                else [d for d in decisions if d.covers(behaviour, run.task)]
            )
            used_decisions.update(covering)
            if not covering:
                behaviour_verdicts.setdefault(behaviour, []).append(verdict)

    def counted(verdicts: list[str]) -> dict[str, Any]:
        entry: dict[str, Any] = {"trials": len(verdicts)}
        if with_verdicts:
            # A grade written by something other than sift can hold any verdict; it is
            # counted under its own name, so the counts always add up to `trials`.
            entry["verdicts"] = {**dict.fromkeys(_VERDICTS, 0), **Counter(verdicts)}
        return entry

    return {
        "suite": suite.name,
        "grader": grader_name,
        "decisions_file": str(decisions_path(suite, grader_name)),
        "tasks": {
            task: {
                **counted(task_verdicts[task]),
                "undecided": [
                    {"behaviour": behaviour, **counted(verdicts)}
                    for behaviour, verdicts in sorted(
                        undecided_verdicts[task].items(), key=lambda item: (-len(item[1]), item[0])
                    )
                ],
            }
            for task in sorted(task_verdicts)
        },
        "incomplete_dirs": incomplete_dirs,
        # Under a task or config filter an entry can look unused while other trials use it.
        "unused_decisions": (
            None
            if tasks or configs or config_slugs or batch or experiment or agent
            else [d.behaviour for d in decisions if d not in used_decisions]
        ),
        "stale_decisions": [
            {"behaviour": d.behaviour, "check": d.check} for d in stale_decisions
        ],
        # Files under a config's own ignore_globs never reach the record, so they cannot be listed.
        "custom_ignore_globs": sorted(custom_ignore_globs),
    }


def format_undecided_text(report: dict[str, Any]) -> str:
    lines: list[str] = []
    for task, entry in report["tasks"].items():
        if not entry["undecided"]:
            lines.append(f"{task}: nothing undecided ({entry['trials']} trials)")
            continue
        lines.append(f"{task}: not decided ({entry['trials']} trials)")
        # Tool and file names come from the agent and can hold newlines or terminal codes.
        lines.extend(
            f"  {row['trials']:>4}  {escape_unprintable(row['behaviour'])}"
            for row in entry["undecided"]
        )
    if not report["tasks"]:
        lines.append("No trials.")
    if report["incomplete_dirs"]:
        lines.append("")
        lines.append(
            f"Warning: {report['incomplete_dirs']} run dir(s) without run.json are not listed"
        )
    if report["unused_decisions"]:
        lines.append("")
        lines.append("Decisions that match no trial: " + ", ".join(report["unused_decisions"]))
    if report["stale_decisions"]:
        lines.append("")
        lines.append(
            f"Warning: decisions skipped, their check is not in grader {report['grader']!r}: "
            + ", ".join(
                f"{escape_unprintable(d['behaviour'])} ({escape_unprintable(d['check'])})"
                for d in report["stale_decisions"]
            )
        )
    if report["custom_ignore_globs"]:
        lines.append("")
        lines.append(
            "Files matching these config ignore_globs are never recorded: "
            + ", ".join(report["custom_ignore_globs"])
        )
    lines.append("")
    lines.append(f"Decide a line in {report['decisions_file']}")
    return "\n".join(lines) + "\n"
