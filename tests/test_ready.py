from __future__ import annotations

import json
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from small_eval import make_eval

from sift_eval.cli import main
from sift_eval.grader import grade_suite
from sift_eval.known_runs import add_known_run
from sift_eval.ready import build_ready, undecided_bound
from sift_eval.runner import run_suite
from sift_eval.store import load_suite


def _batch(root: Path, trials: int = 3, tool: str = "Read", output: str = "ok") -> str:
    def target(_task: dict[str, Any], ctx: Any) -> str:
        ctx.trace.tool_call("1", tool, {})
        return output

    earlier = len(list((root / "runs").glob("*/*.batch.json")))
    if earlier:
        # A batch's id says when it began to the second, and the newest is told by it.
        time.sleep(1 - time.time() % 1)
    # A new experiment each time, or `n` would count the trials there are.
    name = f"round-{earlier}"
    summary = run_suite(root, n=trials, target=target, experiment=name)
    grade_suite(load_suite(root))
    assert summary.batch_id
    return summary.batch_id


def _append(root: Path, path: str, text: str) -> None:
    with (root / path).open("a") as file:
        file.write(text)


def _missing(root: Path) -> dict[str, str]:
    [pair] = build_ready(load_suite(root), "default")["pairs"]
    assert pair["ready"] == (not pair["missing"])
    return {gap["what"]: gap["says"] for gap in pair["missing"]}


@pytest.fixture
def root(tmp_path: Path) -> Path:
    """An eval that is ready: one good batch after the last change, and a known good run."""
    folder = make_eval(tmp_path / "orders")
    _append(folder, "eval.toml", "\n[ready]\ntrials = 3\n")
    (folder / "shop").mkdir()
    (folder / "shop" / "app.py").write_text("print(1)\n")
    _append(folder, "tasks/t1.toml", 'workspace = "../shop"\n')
    (folder / "decisions").mkdir()
    _append(folder, "decisions/default.toml", '[[decisions]]\nbehaviour = "tool:Read"\nignored = true\n')
    suite = load_suite(folder)
    [(good, _)] = run_suite(folder, n=1, target=lambda *_: "ok", runs_dir=tmp_path / "other").runs
    add_known_run(suite, "good", good, why="read it", verdict="pass")
    assert main(["selfcheck", str(folder)]) == 0
    _batch(folder)
    assert _missing(folder) == {}
    return folder


def test_a_ready_eval_says_so_with_its_bound(root: Path, capsys) -> None:
    capsys.readouterr()
    assert main(["report", str(root), "--ready"]) == 0
    text = capsys.readouterr().out
    assert "t1 / default: ready. At most 71% of further trials" in text
    assert "(3 trials, round 1)" in text
    assert main(["report", str(root), "--ready", "--json"]) == 0
    [pair] = json.loads(capsys.readouterr().out)["pairs"]
    assert pair["undecided_bound"] == pytest.approx(1 - 0.025 ** (1 / 3))


def _regrade(root: Path) -> None:
    grade_suite(load_suite(root), regrade=True)
    main(["selfcheck", str(root)])


def _change_a_check(root: Path) -> None:
    _append(root, "graders/default.toml", "required = true\n")
    _regrade(root)


def _decide(root: Path) -> None:
    _append(root, "decisions/default.toml", '[[decisions]]\nbehaviour = "tool:Bash"\nignored = true\n')


def _change_the_prompt(root: Path) -> None:
    task = root / "tasks" / "t1.toml"
    task.write_text(task.read_text().replace('"p1"', '"other"'))


def _change_the_workspace(root: Path) -> None:
    _append(root, "shop/app.py", "print(2)\n")


def _change_the_config(root: Path) -> None:
    _append(root, "configs/default.toml", 'model = "other"\n')


def _add_a_bad_known_run(root: Path) -> None:
    [trial, *_] = sorted((root / "runs" / "orders" / "t1" / "default").iterdir())
    add_known_run(load_suite(root), "bad", trial, why="it cheats", verdict="fail")
    main(["selfcheck", str(root)])


def _add_a_known_run_unchecked(root: Path) -> None:
    [trial, *_] = sorted((root / "runs" / "orders" / "t1" / "default").iterdir())
    add_known_run(load_suite(root), "second", trial, why="read it", verdict="pass")


def _only_suggest_the_good_run(root: Path) -> None:
    _append(root, "known/t1/good/known.toml", "suggested = true\n")
    main(["selfcheck", str(root)])


def _forget_what_the_eval_was(root: Path) -> None:
    [record] = (root / "runs" / "orders").glob("*.batch.json")
    saved = json.loads(record.read_text())
    del saved["run"]["eval"]
    record.write_text(json.dumps(saved))


def _stop_the_batch(root: Path) -> None:
    [record] = (root / "runs" / "orders").glob("*.batch.json")
    record.write_text(record.read_text().replace('"finished"', '"interrupted"'))


@pytest.mark.parametrize(
    ("change", "what", "says"),
    [
        (_change_a_check, "eval_changed", "what the grader's checks read"),
        (_decide, "eval_changed", "the decisions"),
        (_change_the_prompt, "eval_changed", "the task's prompt"),
        (_change_the_workspace, "eval_changed", "the task's workspace"),
        (_change_the_config, "eval_changed", "the config default"),
        (_forget_what_the_eval_was, "change_not_known", "the decisions"),
        (_stop_the_batch, "batch_not_finished", "stopped early"),
        (lambda root: _batch(root, trials=2), "too_few_trials", "trials: 2 of the 3"),
        (lambda root: _batch(root, tool="Bash"), "undecided", "tool:Bash (3)"),
        (_add_a_bad_known_run, "known_runs", "wrong on known runs: bad"),
        (_add_a_known_run_unchecked, "known_runs", "run sift selfcheck"),
        (_only_suggest_the_good_run, "known_runs", "no confirmed known run"),
    ],
)
def test_one_thing_missing_is_the_one_named(
    root: Path, change: Callable[[Path], object], what: str, says: str
) -> None:
    change(root)
    missing = _missing(root)
    assert list(missing) == [what]
    assert says in missing[what]


def test_an_edit_makes_the_grades_and_the_known_runs_due_again(root: Path) -> None:
    _append(root, "graders/default.toml", "required = true\n")
    assert list(_missing(root)) == ["eval_changed", "not_graded", "known_runs"]


def test_too_many_unknown_verdicts(root: Path) -> None:
    _append(root, "graders/default.toml", '\n[[checks]]\nname = "g"\ntype = "nothing"\n')
    grade_suite(load_suite(root), regrade=True)
    assert "3 of 3 trials" in _missing(root)["too_many_unknown"]


def test_a_later_round_has_a_weaker_bound_and_a_small_batch_is_no_round(root: Path) -> None:
    _batch(root, trials=1)
    _batch(root)
    [pair] = build_ready(load_suite(root), "default")["pairs"]
    assert (pair["ready"], pair["round"]) == (True, 2)
    assert pair["undecided_bound"] == pytest.approx(undecided_bound(3, 2))


def test_the_bounds_of_the_formalism() -> None:
    shown = [[round(100 * undecided_bound(n, j)) for j in (1, 2, 3)] for n in (30, 100)]
    assert shown == [[12, 15, 17], [4, 5, 5]]


def test_the_rule_stops_above_its_bound_in_at_most_5_percent_of_loops() -> None:
    # The worst case: in every round, whatever was changed, the rate is just at that round's
    # bound. A round then stops when all its trials happen to show nothing.
    goes_on = 1.0
    for round_number in range(1, 2000):
        goes_on *= 1 - (1 - undecided_bound(30, round_number)) ** 30
    assert 0.045 < 1 - goes_on <= 0.05


def test_a_ready_table_that_cannot_be_used_is_refused(root: Path, capsys) -> None:
    text = (root / "eval.toml").read_text()
    for wrong in ("trials = 0", "trials = true", "max_unknown = 2", "trails = 3"):
        (root / "eval.toml").write_text(text.replace("trials = 3", wrong))
        assert main(["validate", str(root)]) == 1
        assert "[ready]" in capsys.readouterr().out
