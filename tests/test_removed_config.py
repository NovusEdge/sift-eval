"""Grading a trial whose config is no longer in the eval."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest
from small_eval import make_eval, save_trial

from sift_eval.grader import GradeSummary, grade_suite
from sift_eval.store import atomic_write_json, load_json, load_suite


def _eval_with_a_trial_of_a_removed_config(tmp_path: Path, **snapshot: Any) -> tuple[Path, Path]:
    """The check named `runs` leaves a file at the returned path when its command runs."""
    ran = tmp_path / "ran.txt"
    script = tmp_path / "check.py"
    script.write_text(f"open({str(ran)!r}, 'w').close()\n", encoding="utf-8")
    grader = (
        'name = "default"\n\n'
        '[[checks]]\nname = "says_ok"\ntype = "output"\ncontains = "ok"\n\n'
        '[[checks]]\nname = "runs"\ntype = "command"\nneeds_workspace = false\n'
        f"cmd = {json.dumps(f'{sys.executable} {script}')}\n"
    )
    root = make_eval(tmp_path / "orders", grader=grader)
    trial = save_trial(root, "20261225T100000Z-aaa111")
    run = load_json(trial / "run.json")
    run["config"] = "removed"
    run["config_snapshot"] = {"name": "removed", **snapshot}
    atomic_write_json(trial / "run.json", run)
    return root, ran


def _grade(root: Path) -> tuple[GradeSummary, dict[str, Any]]:
    summary = grade_suite(load_suite(root))
    [(_, grade)] = summary.results
    return summary, {check.name: check for check in grade.checks}


@pytest.mark.skipif(sys.platform == "win32", reason="the command is split as a POSIX one")
def test_a_check_does_not_leave_the_sandbox_when_the_config_is_gone(tmp_path: Path) -> None:
    root, ran = _eval_with_a_trial_of_a_removed_config(tmp_path, sandbox="/evals/docker.py")

    summary, checks = _grade(root)

    assert not ran.exists()
    # Not the agent's failure, and a check that runs nothing still has its answer.
    assert {name: check.verdict for name, check in checks.items()} == {
        "says_ok": "pass",
        "runs": "error",
    }
    assert "removed" in checks["runs"].notes
    [warning] = summary.warnings
    assert "removed" in warning and "runs" in warning


@pytest.mark.skipif(sys.platform == "win32", reason="the command is split as a POSIX one")
def test_a_trial_that_had_no_sandbox_is_graded_as_before_and_names_the_lost_variables(
    tmp_path: Path,
) -> None:
    root, ran = _eval_with_a_trial_of_a_removed_config(
        tmp_path, sandbox=None, env_keys=["ORDERS_DB"]
    )

    summary, checks = _grade(root)

    assert ran.exists()
    assert checks["runs"].verdict == "pass"
    [warning] = summary.warnings
    assert "ORDERS_DB" in warning
