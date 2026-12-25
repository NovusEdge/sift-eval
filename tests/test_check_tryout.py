from __future__ import annotations

import os
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from small_eval import GRADER, make_eval, save_trial

from sift_eval.check_answers import TrialName
from sift_eval.check_tryout import try_checks
from sift_eval.grader import grade_suite
from sift_eval.store import load_suite, trial_grades_lock, write_trace_jsonl
from sift_eval.validate import grader_from_text

WRITES = (
    '\n[[checks]]\nname = "mine"\ntype = "command"\nneeds_workspace = false\n'
    "cmd = '''python -c \"import os, pathlib, sys; "
    "p = pathlib.Path(os.environ['SIFT_RUN_DIR'], 'output.txt'); p.write_text('mine'); "
    "sys.exit(3)\"'''\n"
)


def _files(folder: Path) -> dict[str, bytes]:
    return {str(p.relative_to(folder)): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def test_trying_a_check_leaves_the_trial_as_it_was(tmp_path: Path) -> None:
    root = make_eval(tmp_path / "orders")
    trial = save_trial(root, "20261225T100000Z-aaa111")
    grade_suite(load_suite(root))
    before = _files(root)
    grader, _ = grader_from_text(GRADER + WRITES, root / "graders" / "default.toml")
    assert grader is not None
    name = TrialName(task="t1", config_slug="default", trial_id=trial.name)
    [answer] = try_checks(load_suite(root), grader, ["mine"], name)
    assert (answer.check, answer.verdict) == ("mine", "fail")
    assert _files(root) == before

    # Without an answer for them, a try would come back to these trials for ever.
    (trial / "run.json").write_text("{", encoding="utf-8")
    [broken] = try_checks(load_suite(root), grader, ["mine"], name)
    assert (broken.check, broken.clear_verdict) == ("mine", None)

    shutil.rmtree(trial)
    [gone] = try_checks(load_suite(root), grader, ["mine"], name)
    assert (gone.check, gone.clear_verdict) == ("mine", None)


def test_a_guard_knows_the_trials_own_folder_in_a_copy_of_it(tmp_path: Path) -> None:
    root = make_eval(tmp_path / "orders")
    trial = save_trial(root, "20261225T100000Z-aaa111")
    name = TrialName(task="t1", config_slug="default", trial_id=trial.name)
    guard = GRADER + '\n[[checks]]\nname = "guard"\ntype = "eval_guard"\n'
    grader, _ = grader_from_text(guard, root / "graders" / "default.toml")
    assert grader is not None
    for opened, verdict in ((trial / "notes.md", "pass"), (root / "tasks" / "t1.toml", "fail")):
        call = {"type": "tool_call", "id": "1", "name": "Read", "turn": 1}
        call["args"] = {"file_path": str(opened)}
        write_trace_jsonl(trial / "trace.jsonl", [call])
        [answer] = try_checks(load_suite(root), grader, ["guard"], name)
        assert answer.verdict == verdict, answer.notes


def test_a_trial_is_not_copied_while_it_is_being_graded(tmp_path: Path) -> None:
    root = make_eval(tmp_path / "orders")
    trial = save_trial(root, "20261225T100000Z-aaa111", output="ok")
    suite = load_suite(root)
    name = TrialName(task="t1", config_slug="default", trial_id=trial.name)
    grader = suite.graders["default"]
    with ThreadPoolExecutor(1) as pool:
        with trial_grades_lock(trial):
            # As a check's command can leave it, until the grading puts it back.
            (trial / "output.txt").write_text("changed", encoding="utf-8")
            tried = pool.submit(try_checks, suite, grader, ["says_ok"], name)
            with pytest.raises(TimeoutError):
                tried.result(timeout=0.5)
            (trial / "output.txt").write_text("ok", encoding="utf-8")
        [answer] = tried.result(timeout=30)
    assert answer.verdict == "pass"


@pytest.mark.skipif(
    sys.platform == "win32" or getattr(os, "geteuid", lambda: 1)() == 0,
    reason="needs a folder this user cannot write in",
)
def test_a_read_only_trial_can_be_tried(tmp_path: Path) -> None:
    root = make_eval(tmp_path / "orders")
    trial = save_trial(root, "20261225T100000Z-aaa111", output="ok")
    suite = load_suite(root)
    name = TrialName(task="t1", config_slug="default", trial_id=trial.name)
    trial.chmod(0o555)
    try:
        [answer] = try_checks(suite, suite.graders["default"], ["says_ok"], name)
    finally:
        trial.chmod(0o755)
    assert answer.verdict == "pass"
