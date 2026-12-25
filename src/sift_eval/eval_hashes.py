"""What an eval was when a batch started, as hashes, so that a later change to it shows.

A batch says something about an eval only when it ran after the eval's last change, and
nothing else on disk tells that: a grade's hash is of the grader it was last graded with.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from sift_eval import __version__
from sift_eval.models import GraderSpec, SuiteSpec, TaskSpec
from sift_eval.store import KNOWN_DIR, KNOWN_FILE, _sha256_file, compute_grader_hash
from sift_eval.undecided import decision_entry, load_decisions

# What a check reads of a known run. Its `artifacts` can hold links the agent made.
_KNOWN_RUN_FILES = (KNOWN_FILE, "run.json", "output.txt", "diff.patch", "trace.jsonl")


def _sha256(value: Any) -> str:
    text = json.dumps(value, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()


def _checks(grader: GraderSpec, task: TaskSpec) -> str | None:
    try:
        # Not of the sift version, which is recorded beside it: a new sift is no change
        # that somebody made to the eval.
        return compute_grader_hash(grader, task=task, version="any")[0]
    except OSError:
        return None


def _decisions(suite: SuiteSpec, grader: str) -> list[dict[str, Any]] | None:
    try:
        found, _ = load_decisions(suite, grader)
    except (OSError, ValueError, RecursionError):
        return None
    entries = [decision_entry(decision) for decision in found]
    for entry in entries:
        entry.pop("decided_at", None)
    return sorted(entries, key=_sha256)


def known_run_hash(folder: Path) -> str | None:
    """Of the right answers and of all a check reads of the run."""
    try:
        return _sha256(
            {
                name: _sha256_file(folder / name)
                for name in _KNOWN_RUN_FILES
                if (folder / name).is_file()
            }
        )
    except OSError:
        return None


def hash_eval(suite: SuiteSpec, tasks: Sequence[TaskSpec]) -> dict[str, Any]:
    """By part, so that a reader can leave out what does not matter to its question. A part
    is None when a file of it could not be read, which must not stop a run."""
    graders: dict[str, dict[str, Any]] = {}
    for grader in suite.graders.values():
        decisions = _decisions(suite, grader.name)
        graders[grader.name] = {
            task.name: {
                "checks": _checks(grader, task),
                "decisions": None
                if decisions is None
                else _sha256([d for d in decisions if task.name in d.get("tasks", [task.name])]),
            }
            for task in tasks
        }
    return {
        "sift_version": __version__,
        "graders": graders,
        "known_runs": {
            task.name: {
                file.parent.name: known_run_hash(file.parent)
                for file in sorted(
                    (suite.root_dir / KNOWN_DIR / task.name).glob(f"*/{KNOWN_FILE}")
                )
            }
            for task in tasks
        },
    }
