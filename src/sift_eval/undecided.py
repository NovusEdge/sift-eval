"""The behaviours of saved trials that no decision covers.

A behaviour is a tool the agent called (`tool:<name>`) or a file it changed
(`file:<path>`). A person decides each one in `<suite>/decisions/<grader>.toml`, as read
by a named check or as ignored. sift never works a decision out from a check's settings:
if it did, one check that lists every tool would empty the list with nobody deciding.
"""

from __future__ import annotations

import tomllib
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sift_eval.checkers.diff_guard import matches_any_glob
from sift_eval.models import DEFAULT_IGNORE_GLOBS, RunRecord, SuiteSpec
from sift_eval.store import discover_runs, load_trace

INCOMPLETE_PREFIX = "incomplete record: "


@dataclass(frozen=True)
class Decision:
    behaviour: str
    check: str | None
    tasks: tuple[str, ...]

    def covers(self, behaviour: str, task: str) -> bool:
        in_scope = not self.tasks or task in self.tasks
        return in_scope and matches_any_glob(behaviour, [self.behaviour])


def decisions_path(suite: SuiteSpec, grader_name: str) -> Path:
    return suite.root_dir / "decisions" / f"{grader_name}.toml"


def load_decisions(suite: SuiteSpec, grader_name: str) -> list[Decision]:
    path = decisions_path(suite, grader_name)
    if not path.is_file():
        return []
    grader = suite.graders.get(grader_name)
    check_names = {check.name for check in grader.checks} if grader else set()
    entries = tomllib.loads(path.read_text(encoding="utf-8")).get("decisions", [])
    if not isinstance(entries, list):
        raise ValueError(f"{path}: 'decisions' must be a list of tables")

    decisions: list[Decision] = []
    for number, entry in enumerate(entries, 1):
        where = f"{path}: decision {number}"
        behaviour = entry.get("behaviour") if isinstance(entry, dict) else None
        if not isinstance(behaviour, str) or not behaviour:
            raise ValueError(f"{where} needs a 'behaviour' such as \"tool:Bash\" or \"file:src/**\"")
        check = entry.get("check")
        ignored = entry.get("ignored", False)
        if (check is None) == (ignored is not True):
            raise ValueError(f"{where} ({behaviour}) needs either check = \"<name>\" or ignored = true")
        if check is not None and check not in check_names:
            # The behaviour was decided as read by this check, so without the check it is undecided.
            raise ValueError(f"{where} ({behaviour}) names check {check!r}, not in grader {grader_name!r}")
        tasks = entry.get("tasks", [])
        unknown_tasks = sorted(set(tasks) - set(suite.tasks))
        if unknown_tasks:
            raise ValueError(f"{where} ({behaviour}) names unknown task(s): {', '.join(unknown_tasks)}")
        decisions.append(Decision(behaviour=behaviour, check=check, tasks=tuple(tasks)))
    return decisions


def trial_behaviours(trial_dir: Path, run: RunRecord) -> set[str]:
    """What one trial shows. An incomplete record adds a behaviour no decision can cover,
    because the missing part could hold anything."""
    behaviours: set[str] = set()
    trace_path = trial_dir / "trace.jsonl"
    events, bad_lines = load_trace(trace_path)
    if not trace_path.is_file():
        behaviours.add(INCOMPLETE_PREFIX + "no steps recorded")
    if bad_lines:
        behaviours.add(INCOMPLETE_PREFIX + "unreadable line in trace.jsonl")
    for event in events:
        if event.get("type") != "tool_call":
            continue
        name = str(event.get("name") or "")
        behaviours.add(f"tool:{name}" if name else INCOMPLETE_PREFIX + "tool call without a name")

    workspace = run.workspace or {}
    if workspace.get("diff_truncated"):
        behaviours.add(INCOMPLETE_PREFIX + "diff truncated")
    # Trials saved before the flag existed carry only the error text.
    if workspace.get("diff_capture_failed") or "diff capture failed" in (run.error or ""):
        behaviours.add(INCOMPLETE_PREFIX + "diff capture failed")
    changed = workspace.get("changed_files") or {}
    for kind in ("added", "modified", "deleted"):
        behaviours.update(f"file:{path}" for path in changed.get(kind, []))
    return behaviours


def build_undecided(
    suite: SuiteSpec,
    grader_name: str,
    *,
    tasks: Sequence[str] | None = None,
    configs: Sequence[str] | None = None,
) -> dict[str, Any]:
    decisions = load_decisions(suite, grader_name)
    runs, _ = discover_runs(suite.runs_dir, suite.name, tasks=tasks, configs=configs)

    trial_counts: dict[str, int] = {}
    undecided_counts: dict[str, dict[str, int]] = {}
    used_decisions: set[Decision] = set()
    custom_ignore_globs: set[str] = set()
    for trial_dir, run in runs:
        if run.status == "infra_error":
            continue
        trial_counts[run.task] = trial_counts.get(run.task, 0) + 1
        task_counts = undecided_counts.setdefault(run.task, {})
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
                task_counts[behaviour] = task_counts.get(behaviour, 0) + 1

    return {
        "suite": suite.name,
        "grader": grader_name,
        "decisions_file": str(decisions_path(suite, grader_name)),
        "tasks": {
            task: {
                "trials": trial_counts[task],
                "undecided": [
                    {"behaviour": behaviour, "trials": count}
                    for behaviour, count in sorted(
                        undecided_counts[task].items(), key=lambda item: (-item[1], item[0])
                    )
                ],
            }
            for task in sorted(trial_counts)
        },
        "unused_decisions": [d.behaviour for d in decisions if d not in used_decisions],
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
        lines.extend(f"  {row['trials']:>4}  {row['behaviour']}" for row in entry["undecided"])
    if not report["tasks"]:
        lines.append("No trials.")
    if report["unused_decisions"]:
        lines.append("")
        lines.append("Decisions that match no trial: " + ", ".join(report["unused_decisions"]))
    if report["custom_ignore_globs"]:
        lines.append("")
        lines.append(
            "Files matching these config ignore_globs are never recorded: "
            + ", ".join(report["custom_ignore_globs"])
        )
    lines.append("")
    lines.append(f"Decide a line in {report['decisions_file']}")
    return "\n".join(lines) + "\n"
