"""The behaviours of saved trials that no decision covers.

A behaviour is a tool the agent called (`tool:<name>`) or a file it changed
(`file:<path>`). A person decides each one as read by a named check or as ignored: by
hand in `<suite>/decisions/<grader>.toml`, or through `sift serve`, which saves to the
`.json` file beside it. sift never works a decision out from a check's settings:
if it did, one check that lists every tool would empty the list with nobody deciding.
"""

from __future__ import annotations

import json
import re
import threading
import tomllib
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

from sift_eval.metrics import escape_unprintable
from sift_eval.models import DEFAULT_IGNORE_GLOBS, RunRecord, SuiteSpec
from sift_eval.patch import patch_files, read_patch
from sift_eval.store import (
    atomic_write_text,
    discover_runs,
    load_trace,
    read_grade,
    utc_now_iso,
)

INCOMPLETE_PREFIX = "incomplete record: "


_DECISION_KEYS = {"behaviour", "check", "ignored", "tasks"}
_SAVED_DECISION_KEYS = _DECISION_KEYS | {"match", "decided_at"}
_SAVED_DECISIONS_VERSION = 1
# One server answers several requests at a time, and a save reads the file before it writes.
# ponytail: the lock holds within one process. Two servers on one eval can lose a save;
# a lock file beside the JSON is the fix if that is ever how sift is run.
_saved_decisions_lock = threading.Lock()
# Longer than any path Linux allows, and short enough that the file stays readable.
_MAX_SAVED_BEHAVIOUR_CHARS = 4096
# Each `*` is a place the match can back up to. On a 120-character file name a pattern of
# five `**` took 4 seconds to try, with every other request waiting; four took 0.2.
_MAX_PATTERN_STARS = 8


@lru_cache(maxsize=None)
def _pattern_regex(pattern: str) -> re.Pattern[str]:
    """`**` matches anything, `*` and `?` stay inside one path segment, the rest is literal.

    Narrower than fnmatch on purpose: a pattern that covers more than it reads as hides
    behaviours, so `src/*.py` must not reach `src/auth/secret.py` and `[id]` is no character class.
    """
    wildcards = {"**": ".*", "*": "[^/]*", "?": "[^/]"}
    parts = re.split(r"(\*\*|\*|\?)", pattern)
    return re.compile("".join(wildcards.get(part) or re.escape(part) for part in parts), re.DOTALL)


MATCH_EXACT = "exact"
MATCH_PATTERN = "pattern"


@dataclass(frozen=True)
class Decision:
    behaviour: str
    check: str | None
    tasks: tuple[str, ...]
    match: str = MATCH_PATTERN
    """`pattern` reads `behaviour` with wildcards; `exact` covers that one behaviour only."""
    decided_at: str | None = None
    saved_by_sift: bool = False
    """From the file sift writes, not the one a person edits."""

    def covers(self, behaviour: str, task: str) -> bool:
        if self.tasks and task not in self.tasks:
            return False
        if self.match == MATCH_EXACT:
            return behaviour == self.behaviour
        return _pattern_regex(self.behaviour).fullmatch(behaviour) is not None


class DecisionsFileError(ValueError):
    """A decisions file that cannot be used as written. The message names the file."""


class DecisionRefusedError(ValueError):
    """A decision that sift was asked to save and cannot. The message says why."""


def decisions_path(suite: SuiteSpec, grader_name: str) -> Path:
    return suite.root_dir / "decisions" / f"{grader_name}.toml"


def saved_decisions_path(suite: SuiteSpec, grader_name: str) -> Path:
    """The file sift writes, beside the one a person edits. sift never writes that one."""
    return suite.root_dir / "decisions" / f"{grader_name}.json"


def _decision_from_entry(
    entry: Any,
    where: str,
    suite: SuiteSpec,
    *,
    saved_by_sift: bool,
    default_match: str,
    refuse_unknown_tasks: bool = True,
) -> Decision:
    """The decision an entry of either file describes. Raises ValueError, led by `where`."""
    behaviour = entry.get("behaviour") if isinstance(entry, dict) else None
    if not isinstance(behaviour, str) or not behaviour:
        raise ValueError(f"{where} needs a 'behaviour' such as \"tool:Bash\" or \"file:src/**\"")
    where = f"{where} ({behaviour})"
    # A misspelled key such as `task` would otherwise widen the entry to every task.
    known_keys = _SAVED_DECISION_KEYS if saved_by_sift else _DECISION_KEYS
    unknown_keys = sorted(set(entry) - known_keys)
    if unknown_keys:
        raise ValueError(f"{where} has unknown key(s): {', '.join(unknown_keys)}")
    check = entry.get("check")
    ignored = entry.get("ignored", False)
    if not isinstance(ignored, bool) or not isinstance(check, str | None):
        raise ValueError(f"{where} needs 'ignored' as true or false and 'check' as a name")
    if (check is None) == (not ignored):
        raise ValueError(f"{where} needs either check = \"<name>\" or ignored = true")
    tasks = entry.get("tasks")
    if tasks is not None:
        is_name_list = isinstance(tasks, list) and all(isinstance(t, str) for t in tasks)
        if not is_name_list or not tasks:
            raise ValueError(f"{where} needs 'tasks' as a non-empty list of task names")
        unknown_tasks = sorted(set(tasks) - set(suite.tasks))
        if unknown_tasks and refuse_unknown_tasks:
            raise ValueError(f"{where} names unknown task(s): {', '.join(unknown_tasks)}")
    match = entry.get("match", default_match)
    if match not in (MATCH_EXACT, MATCH_PATTERN):
        raise ValueError(f"{where} needs 'match' as \"{MATCH_EXACT}\" or \"{MATCH_PATTERN}\"")
    decided_at = entry.get("decided_at")
    if not isinstance(decided_at, str | None):
        raise ValueError(f"{where} needs 'decided_at' as a time")
    return Decision(
        behaviour=behaviour,
        check=check,
        tasks=tuple(tasks or ()),
        match=match,
        decided_at=decided_at,
        saved_by_sift=saved_by_sift,
    )


def _hand_written_decisions(suite: SuiteSpec, grader_name: str) -> list[Decision]:
    path = decisions_path(suite, grader_name)
    if not path.is_file():
        return []
    try:
        entries = tomllib.loads(path.read_text(encoding="utf-8")).get("decisions", [])
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        raise DecisionsFileError(f"{path}: {exc}") from exc
    if not isinstance(entries, list):
        raise DecisionsFileError(f"{path}: 'decisions' must be a list of tables")
    try:
        return [
            _decision_from_entry(
                entry,
                f"{path}: decision {number}",
                suite,
                saved_by_sift=False,
                default_match=MATCH_PATTERN,
            )
            for number, entry in enumerate(entries, 1)
        ]
    except ValueError as exc:
        raise DecisionsFileError(str(exc)) from exc


def _saved_decisions(suite: SuiteSpec, grader_name: str) -> list[Decision]:
    path = saved_decisions_path(suite, grader_name)
    if not path.is_file():
        return []
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, RecursionError) as exc:
        raise DecisionsFileError(f"{path}: {exc}") from exc
    entries = document.get("decisions") if isinstance(document, dict) else None
    if not isinstance(entries, list) or document.get("version") != _SAVED_DECISIONS_VERSION:
        raise DecisionsFileError(
            f"{path}: expected {{\"version\": {_SAVED_DECISIONS_VERSION}, \"decisions\": [...]}}"
        )
    try:
        return [
            _decision_from_entry(
                entry,
                f"{path}: decision {number}",
                suite,
                saved_by_sift=True,
                default_match=MATCH_PATTERN,
                # A task renamed after the decision was saved must not stop the file from
                # loading: the request that removes the decision loads it first.
                refuse_unknown_tasks=False,
            )
            for number, entry in enumerate(entries, 1)
        ]
    except ValueError as exc:
        raise DecisionsFileError(str(exc)) from exc


def _check_names(suite: SuiteSpec, grader_name: str) -> set[str]:
    grader = suite.graders.get(grader_name)
    return {check.name for check in grader.checks} if grader else set()


def _what_is_gone(decision: Decision, suite: SuiteSpec, check_names: set[str]) -> str | None:
    """What a decision names that the eval no longer has, or None when it can still apply."""
    if decision.check is not None and decision.check not in check_names:
        return f"check {decision.check}"
    if decision.tasks and not set(decision.tasks) & set(suite.tasks):
        return "task " + ", ".join(decision.tasks)
    return None


def load_decisions(suite: SuiteSpec, grader_name: str) -> tuple[list[Decision], list[Decision]]:
    """Both files' decisions, and apart from them the ones that name what the eval lacks.

    A behaviour was decided as read by its check, so without the check that entry decides
    nothing, and neither does a saved entry for tasks that are all gone. Such an entry is
    set aside, not refused: another entry may still cover the behaviour.
    """
    check_names = _check_names(suite, grader_name)
    decisions: list[Decision] = []
    stale: list[Decision] = []
    for decision in (
        *_hand_written_decisions(suite, grader_name),
        *_saved_decisions(suite, grader_name),
    ):
        is_stale = _what_is_gone(decision, suite, check_names) is not None
        (stale if is_stale else decisions).append(decision)
    return decisions, stale


def decision_entry(decision: Decision) -> dict[str, Any]:
    """A decision as an entry of the file sift writes."""
    entry: dict[str, Any] = {"behaviour": decision.behaviour, "match": decision.match}
    if decision.check is None:
        entry["ignored"] = True
    else:
        entry["check"] = decision.check
    if decision.tasks:
        entry["tasks"] = list(decision.tasks)
    if decision.decided_at is not None:
        entry["decided_at"] = decision.decided_at
    return entry


def described_decision(decision: Decision) -> dict[str, Any]:
    """A decision as a request is shown it: its entry, and which file holds it."""
    # Only a decision sift saved can be removed by a request.
    return {**decision_entry(decision), "source": "saved" if decision.saved_by_sift else "file"}


def parse_decision(suite: SuiteSpec, grader_name: str, entry: Any) -> Decision:
    """The decision a request asks sift to save, covering one behaviour unless it says `pattern`.

    Raises DecisionRefusedError for an entry the hand-edited file would refuse too, for one
    that sets `decided_at` or names a check the grader lacks, and for one that could cover
    nothing or would cost too much to keep or to match.
    """
    _require_grader(suite, grader_name)
    if isinstance(entry, dict) and "decided_at" in entry:
        raise DecisionRefusedError("decision has unknown key(s): decided_at")
    try:
        decision = _decision_from_entry(
            entry, "decision", suite, saved_by_sift=True, default_match=MATCH_EXACT
        )
    except ValueError as exc:
        raise DecisionRefusedError(str(exc)) from exc
    if decision.check is not None and decision.check not in _check_names(suite, grader_name):
        raise DecisionRefusedError(
            f"decision ({decision.behaviour}) names check {decision.check!r}, "
            f"which grader {grader_name!r} does not have"
        )
    if len(decision.behaviour) > _MAX_SAVED_BEHAVIOUR_CHARS:
        raise DecisionRefusedError(
            f"decision's behaviour is over {_MAX_SAVED_BEHAVIOUR_CHARS} characters"
        )
    if decision.match == MATCH_EXACT and not decision.behaviour.startswith(("tool:", "file:")):
        raise DecisionRefusedError(
            f"decision ({decision.behaviour}) covers nothing: "
            'a behaviour starts with "tool:" or "file:"'
        )
    if decision.match == MATCH_PATTERN and decision.behaviour.count("*") > _MAX_PATTERN_STARS:
        raise DecisionRefusedError(
            f"decision ({decision.behaviour}) has more than {_MAX_PATTERN_STARS} '*' characters"
        )
    return replace(decision, tasks=tuple(sorted(set(decision.tasks))))


def _require_grader(suite: SuiteSpec, grader_name: str) -> None:
    # The name becomes the saved file's name. One from `?grader=` was checked already; the
    # server's `-g` and the eval's `default_grader` reach here as written.
    if grader_name not in suite.graders:
        raise DecisionRefusedError(f"eval has no grader named {grader_name!r}")


def _same_slot(decision: Decision, behaviour: str, match: str, tasks: Sequence[str]) -> bool:
    return (decision.behaviour, decision.match, set(decision.tasks)) == (
        behaviour,
        match,
        set(tasks),
    )


def _write_saved_decisions(path: Path, decisions: list[Decision]) -> None:
    entries = sorted(
        (decision_entry(decision) for decision in decisions),
        key=lambda entry: (entry["behaviour"], entry.get("tasks", []), entry["match"]),
    )
    # One entry on each line, so that a commit of the file shows one line per decision.
    lines = ",\n".join(json.dumps(entry, sort_keys=True) for entry in entries)
    text = f'{{"version": {_SAVED_DECISIONS_VERSION}, "decisions": [\n{lines}\n]}}\n'
    # A behaviour is a name the agent chose. Whatever it holds, the file must read back as
    # exactly these entries before it replaces the one on disk.
    if json.loads(text) != {"version": _SAVED_DECISIONS_VERSION, "decisions": entries}:
        raise DecisionsFileError(f"{path}: the decisions do not survive being written")
    atomic_write_text(path, text)


def save_decision(suite: SuiteSpec, grader_name: str, decision: Decision) -> Decision:
    """Add a decision to the file sift writes, in place of one for the same behaviour,
    match and tasks. Returns it as saved, with the time."""
    saved = replace(decision, decided_at=utc_now_iso(), saved_by_sift=True)
    with _saved_decisions_lock:
        kept = [
            other
            for other in _saved_decisions(suite, grader_name)
            if not _same_slot(other, saved.behaviour, saved.match, saved.tasks)
        ]
        _write_saved_decisions(saved_decisions_path(suite, grader_name), [*kept, saved])
    return saved


def remove_saved_decision(
    suite: SuiteSpec, grader_name: str, behaviour: str, *, match: str, tasks: Sequence[str]
) -> bool:
    """Take a decision out of the file sift writes. False when the file has no such decision."""
    _require_grader(suite, grader_name)
    with _saved_decisions_lock:
        before = _saved_decisions(suite, grader_name)
        kept = [other for other in before if not _same_slot(other, behaviour, match, tasks)]
        if len(kept) == len(before):
            return False
        _write_saved_decisions(saved_decisions_path(suite, grader_name), kept)
    return True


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
    since: datetime | None = None,
    until: datetime | None = None,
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
        since=since,
        until=until,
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
    since: datetime | None = None,
    until: datetime | None = None,
    with_verdicts: bool = False,
    with_decided: bool = False,
) -> dict[str, Any]:
    """The undecided list per task.

    `with_verdicts` adds, to each task and each of its lines, how the trials counted there
    were graded, so a line can be set against its task: 3 of the 4 trials that call a tool
    failing means little until the task as a whole is seen to fail 3 in 20.

    `with_decided` adds to each task the behaviours a decision covers, counted the same
    way, each with the decisions that cover it. Without it a behaviour is gone from the
    answer the moment it is decided, and nothing says how much one decision took with it.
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
        since=since,
        until=until,
    )
    is_filtered = bool(
        tasks or configs or config_slugs or batch or experiment or agent or since or until
    )

    # Per task, the verdict of each trial, and of each trial that shows an undecided behaviour.
    task_verdicts: dict[str, list[str]] = {}
    undecided_verdicts: dict[str, dict[str, list[str]]] = {}
    decided_verdicts: dict[str, dict[str, list[str]]] = {}
    # Per task and decided behaviour, the decisions that cover it. They are the same for
    # every trial of the task, since a decision looks at the task and the behaviour only.
    covered_by: dict[str, dict[str, list[Decision]]] = {}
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
                continue
            decided_verdicts.setdefault(run.task, {}).setdefault(behaviour, []).append(verdict)
            covered_by.setdefault(run.task, {})[behaviour] = covering

    def counted(verdicts: list[str]) -> dict[str, Any]:
        entry: dict[str, Any] = {"trials": len(verdicts)}
        if with_verdicts:
            # A grade written by something other than sift can hold any verdict; it is
            # counted under its own name, so the counts always add up to `trials`.
            entry["verdicts"] = {**dict.fromkeys(_VERDICTS, 0), **Counter(verdicts)}
        return entry

    def lines(verdicts_by_behaviour: dict[str, list[str]]) -> list[dict[str, Any]]:
        """One line for each behaviour, the one most trials show first."""
        most_shown_first = sorted(
            verdicts_by_behaviour.items(), key=lambda item: (-len(item[1]), item[0])
        )
        return [
            {"behaviour": behaviour, **counted(verdicts)} for behaviour, verdicts in most_shown_first
        ]

    def task_entry(task: str) -> dict[str, Any]:
        entry = {**counted(task_verdicts[task]), "undecided": lines(undecided_verdicts[task])}
        if with_decided:
            entry["decided"] = [
                {
                    **line,
                    "decisions": [
                        described_decision(d) for d in covered_by[task][line["behaviour"]]
                    ],
                }
                for line in lines(decided_verdicts.get(task, {}))
            ]
        return entry

    return {
        "suite": suite.name,
        "grader": grader_name,
        "decisions_file": str(decisions_path(suite, grader_name)),
        "tasks": {task: task_entry(task) for task in sorted(task_verdicts)},
        "incomplete_dirs": incomplete_dirs,
        # Under any filter an entry can look unused while other trials use it.
        "unused_decisions": (
            None if is_filtered else [d.behaviour for d in decisions if d not in used_decisions]
        ),
        "stale_decisions": [
            {
                "behaviour": d.behaviour,
                "check": d.check,
                # Two decisions can name one behaviour for different tasks.
                "tasks": list(d.tasks),
                "gone": _what_is_gone(d, suite, _check_names(suite, grader_name)),
            }
            for d in stale_decisions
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
        # A saved decision carries a name the agent chose, as the lines above do.
        lines.append(
            "Decisions that match no trial: "
            + ", ".join(escape_unprintable(b) for b in report["unused_decisions"])
        )
    if report["stale_decisions"]:
        lines.append("")
        lines.append(
            "Warning: decisions skipped, what they name is not in the eval "
            f"or in grader {report['grader']!r}: "
            + ", ".join(
                f"{escape_unprintable(d['behaviour'])} ({escape_unprintable(d['gone'])})"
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
