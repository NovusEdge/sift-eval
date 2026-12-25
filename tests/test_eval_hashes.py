from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from small_eval import make_eval, save_trial

from sift_eval.eval_hashes import hash_eval
from sift_eval.known_runs import add_known_run
from sift_eval.runner import run_suite
from sift_eval.store import load_suite

DECISION = '[[decisions]]\nbehaviour = "tool:Bash"\nignored = true\n'


@pytest.fixture
def root(tmp_path: Path) -> Path:
    folder = make_eval(tmp_path / "orders")
    overlay = tmp_path / "hidden"
    overlay.mkdir()
    (overlay / "test_x.py").write_text("assert True\n")
    (folder / "tasks" / "t1.toml").write_text(
        'name = "t1"\nprompt = "p1"\noverlay = "../../hidden"\n'
    )
    (folder / "tasks" / "t2.toml").write_text('name = "t2"\nprompt = "p2"\n')
    (folder / "decisions").mkdir()
    (folder / "decisions" / "default.toml").write_text(DECISION)
    trial = save_trial(folder, "20261225T100000Z-aaa111")
    add_known_run(load_suite(folder), "good", trial, why="read it", verdict="pass")
    return folder


def _hashes(root: Path) -> dict[str, Any]:
    suite = load_suite(root)
    return hash_eval(suite, list(suite.tasks.values()))


def _append(path: str, text: str) -> Callable[[Path], None]:
    def change(root: Path) -> None:
        with (root / path).open("a") as file:
            file.write(text)

    return change


def _differing(before: Any, after: Any, at: str = "") -> set[str]:
    if isinstance(before, dict) and isinstance(after, dict):
        return {
            path
            for key in before.keys() | after.keys()
            for path in _differing(before.get(key), after.get(key), f"{at}/{key}")
        }
    return set() if before == after else {at}


@pytest.mark.parametrize(
    ("change", "differing"),
    [
        (
            _append("graders/default.toml", "required = true\n"),
            {"/graders/default/t1/checks", "/graders/default/t2/checks"},
        ),
        (_append("../hidden/test_x.py", "assert 1\n"), {"/graders/default/t1/checks"}),
        (
            _append("decisions/default.toml", DECISION.replace("Bash", "Read") + 'tasks = ["t2"]\n'),
            {"/graders/default/t2/decisions"},
        ),
        (_append("known/t1/good/known.toml", "# read again\n"), {"/known_runs/t1/good"}),
        # Neither says anything about what counts as good.
        (_append("graders/default.toml", "# a note\n"), set()),
        (_append("decisions/default.toml", "# a note\n"), set()),
    ],
    ids=["check", "hidden_test", "decision", "known_run", "grader_comment", "decision_comment"],
)
def test_a_change_to_the_eval_shows_in_the_part_it_is_about(
    root: Path, change: Callable[[Path], None], differing: set[str]
) -> None:
    before = _hashes(root)
    change(root)
    assert _differing(before, _hashes(root)) == differing


def test_a_batch_keeps_what_the_eval_was_when_it_started(root: Path) -> None:
    at_start = _hashes(root)
    grader = root / "graders" / "default.toml"
    edited = grader.read_text() + "required = true\n"

    def edit_the_grader(_task: dict[str, Any], _ctx: Any) -> str:
        grader.write_text(edited)
        return "ok"

    summary = run_suite(root, tasks=["t2"], n=2, target=edit_the_grader)
    record = root / "runs" / "orders" / f"{summary.batch_id}.batch.json"
    kept = json.loads(record.read_text())["run"]["eval"]
    assert kept["graders"] == {"default": {"t2": at_start["graders"]["default"]["t2"]}}
    assert kept["known_runs"] == {"t2": {}}
    assert _hashes(root)["graders"]["default"]["t2"] != kept["graders"]["default"]["t2"]


def test_a_decisions_file_that_cannot_be_read_does_not_stop_a_run(root: Path) -> None:
    (root / "decisions" / "default.toml").write_text("= =\n")
    assert _hashes(root)["graders"]["default"]["t1"]["decisions"] is None
    assert run_suite(root, tasks=["t2"], n=1, target=lambda *_: "ok").ok == 1
