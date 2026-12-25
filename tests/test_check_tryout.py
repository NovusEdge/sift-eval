from __future__ import annotations

import shutil
from pathlib import Path

from small_eval import GRADER, make_eval, save_trial

from sift_eval.check_answers import TrialName
from sift_eval.check_tryout import try_checks
from sift_eval.grader import grade_suite
from sift_eval.store import load_suite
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
