from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pytest
from small_eval import GRADER, accept_change, make_eval

from sift_eval.eval_hashes import hash_eval
from sift_eval.runner import run_suite
from sift_eval.store import load_suite
from sift_eval.versions import store_versions

SCRIPTED = """name = "default"

[[checks]]
name = "script"
type = "exec"
cmd = "../checks/ok.py"
"""
STRICTER = GRADER.replace('"ok"', '"done"')


@pytest.fixture
def root(tmp_path: Path) -> Path:
    return make_eval(tmp_path / "orders")


def _store(root: Path, why: str = "hand edit") -> None:
    suite = load_suite(root)
    store_versions(suite, list(suite.tasks.values()), why)


def _versions(root: Path) -> dict[str, dict[str, Any]]:
    folder = root / ".sift" / "versions"
    return {path.stem: json.loads(path.read_text("utf-8")) for path in folder.glob("*.json")}


def _content(root: Path, version: dict[str, Any], path: str) -> str:
    return (root / ".sift" / "versions" / "blobs" / version["files"][path]).read_text("utf-8")


def test_a_version_is_stored_once_and_a_changed_script_makes_another(tmp_path: Path) -> None:
    root = make_eval(tmp_path / "orders", grader=SCRIPTED)
    script = root / "checks" / "ok.py"
    script.parent.mkdir()
    script.write_text("first\n", "utf-8")
    hidden = root / "hidden" / "t1" / "test_hidden.py"
    hidden.parent.mkdir(parents=True)
    hidden.write_text("assert True\n", "utf-8")
    with (root / "tasks" / "t1.toml").open("a", encoding="utf-8") as task:
        task.write('overlay = "../hidden/t1"\n')

    _store(root)
    first = _versions(root)
    _store(root, "not the reason")
    assert _versions(root) == first

    script.write_text("second\n", "utf-8")
    _store(root)
    second = _versions(root)

    assert len(second) == 2
    # The version is the one a batch record names.
    suite = load_suite(root)
    now = hash_eval(suite, list(suite.tasks.values()))["graders"]["default"]["t1"]["checks"]
    assert _content(root, second[now], "checks/ok.py") == "second\n"
    (before,) = first.values()
    assert _content(root, before, "checks/ok.py") == "first\n"
    assert _content(root, before, "hidden/t1/test_hidden.py") == "assert True\n"
    # The grader and the hidden test are the same in both, and each is kept once.
    assert len(list((root / ".sift" / "versions" / "blobs").iterdir())) == 4


def test_an_older_version_is_rebuilt_from_the_proposal_that_replaced_it(root: Path) -> None:
    accept_change(root, STRICTER)
    shutil.rmtree(root / ".sift")

    _store(root)

    by_text = {
        _content(root, version, "graders/default.toml"): version
        for version in _versions(root).values()
    }
    assert by_text[GRADER]["rebuilt"] is True
    assert by_text[GRADER]["why"] == "t"
    assert by_text[STRICTER]["rebuilt"] is False


def test_accepting_stores_the_replaced_version_and_the_new_one(root: Path) -> None:
    accept_change(root, STRICTER)

    why = {
        _content(root, version, "graders/default.toml"): (version["why"], version["rebuilt"])
        for version in _versions(root).values()
    }
    assert why == {GRADER: ("hand edit", False), STRICTER: ("t", False)}


def test_a_version_that_cannot_be_stored_does_not_stop_a_run(root: Path) -> None:
    (root / ".sift").write_text("a file where the folder belongs", "utf-8")

    summary = run_suite(root, n=1, target=lambda *_: "ok")

    assert summary.ok == 1
    assert summary.warnings
