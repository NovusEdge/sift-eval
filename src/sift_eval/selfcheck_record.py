"""What `sift selfcheck` last found, kept so that a report can use it without running a check.

Apart from `selfcheck`, which loads what runs and grades trials.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from sift_eval.models import SuiteSpec
from sift_eval.store import atomic_write_json, load_json


def _path(suite: SuiteSpec, grader: str) -> Path:
    return suite.runs_dir / suite.name / f"{grader}.selfcheck.json"


def read_selfcheck(suite: SuiteSpec, grader: str) -> dict[str, dict[str, Any]]:
    """By task. Empty without a file that can be read, which only means: check again."""
    try:
        tasks = load_json(_path(suite, grader)).get("tasks")
    except (OSError, ValueError, AttributeError, RecursionError):
        return {}
    if not isinstance(tasks, dict):
        return {}
    return {name: found for name, found in tasks.items() if isinstance(found, dict)}


def save_selfcheck(
    suite: SuiteSpec, hashes: dict[str, Any], result: dict[str, Any], *, checked_at: str
) -> None:
    """`hashes` are those of the eval before the check began. Tasks it left out keep theirs."""
    grader = result["grader"]
    tasks = read_selfcheck(suite, grader)
    for row in result["tasks"]:
        name = row["task"]
        tasks[name] = {
            "checked_at": checked_at,
            "config": result["config"],
            "sift_version": hashes["sift_version"],
            "checks": hashes["graders"][grader][name]["checks"],
            "known_runs": hashes["known_runs"][name],
            "does_nothing": row["verdict"],
            # True also for a task without tests to delete.
            "tests_deleted_fails": all(
                other["verdict"] == "fail"
                for other in result["tests_deleted"]
                if other["task"] == name
            ),
            # Without those that are about another grader, which `known_runs` has too.
            "known": {
                known["name"]: {
                    "suggested": known["suggested"],
                    "has_to_pass": known["expected"]["verdict"] == "pass",
                    "wrong": known["wrong"],
                }
                for known in result["known"]
                if known["task"] == name
            },
        }
    path = _path(suite, grader)
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_json(path, {"grader": grader, "tasks": tasks})
