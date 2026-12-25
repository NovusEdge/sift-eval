from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import TypeAdapter
from small_eval import make_eval, save_trial
from test_serve import _request, _running_server

from sift_eval import api_models as models
from sift_eval.eval_hashes import known_run_hash
from sift_eval.known_runs import add_known_run, confirm_known_run, load_known_runs
from sift_eval.store import load_suite

BASE = "/api/evals/orders/known"
DIFF = "diff --git a/a.py b/a.py\n--- a/a.py\n+++ b/a.py\n@@ -1 +1 @@\n-old\n+new\n"


@pytest.fixture
def root(tmp_path: Path) -> Path:
    root = make_eval(tmp_path / "orders")
    trial = save_trial(root, "20261225T100000Z-aaa111", output="ok", diff=DIFF)
    add_known_run(
        load_suite(root), "good", trial, why="read it", verdict="pass", suggested=True
    )
    return root


def _ask(addr: tuple[str, int], path: str, model: type, **more: Any) -> dict[str, Any]:
    status, _, body = _request(addr, path, **more)
    answer = json.loads(body)
    assert status == 200, answer
    TypeAdapter(model).validate_python(answer, strict=True)
    return answer


def test_a_suggested_run_is_read_and_confirmed(root: Path) -> None:
    known_toml = root / "known" / "t1" / "good" / "known.toml"
    known_toml.write_text("# mine\n" + known_toml.read_text() + "\n[checks]\nsays_ok = 'pass'\n")
    with _running_server(root) as addr:
        [listed] = _ask(addr, BASE, models.KnownRunList)["runs"]
        assert (listed["suggested"], listed["verdict"]) == (True, "pass")
        read = _ask(addr, f"{BASE}/t1/good", models.KnownRunDetail)
        assert (read["diff"], read["output"]) == (DIFF, "ok")

        confirm = {"method": "POST", "body": {"digest": read["digest"]}}
        confirmed = _ask(addr, f"{BASE}/t1/good/confirm", models.KnownRunDetail, **confirm)
        assert not confirmed["suggested"]
        # What the person wrote in the file stays.
        assert known_toml.read_text().startswith("# mine\nwhy = ")
        assert "suggested" not in known_toml.read_text()

        # The page of someone who read it before that.
        status, _, body = _request(addr, f"{BASE}/t1/good/confirm", **confirm)
        assert (status, json.loads(body)["code"]) == (409, "known_run_changed")
        status, _, body = _request(addr, f"{BASE}/t1/..%2Fgood")
        assert (status, json.loads(body)["code"]) == (404, "known_run_not_found")


def test_an_answer_an_agent_turned_around_is_not_confirmed(root: Path) -> None:
    folder = root / "known" / "t1" / "good"
    with _running_server(root) as addr:
        read = _ask(addr, f"{BASE}/t1/good", models.KnownRunDetail)
        text = (folder / "known.toml").read_text()
        (folder / "known.toml").write_text(text.replace('"pass"', '"fail"'))
        confirm = {"method": "POST", "body": {"digest": read["digest"]}}
        status, _, _ = _request(addr, f"{BASE}/t1/good/confirm", **confirm)
    assert status == 409
    [known] = load_known_runs(load_suite(root))
    assert known.suggested


def test_a_damaged_file_does_not_hide_the_other_runs(root: Path) -> None:
    (root / "known" / "t1" / "bad").mkdir()
    (root / "known" / "t1" / "bad" / "known.toml").write_text("why = ")
    with _running_server(root) as addr:
        answer = _ask(addr, BASE, models.KnownRunList)
    assert [run["name"] for run in answer["runs"]] == ["good"]
    assert len(answer["unreadable"]) == 1


def test_a_file_that_cannot_be_edited_safely_is_left_alone(root: Path) -> None:
    folder = root / "known" / "t1" / "good"
    text = "why = '''\nsuggested = true\n'''\nverdict = 'pass'\nsuggested = true\n"
    (folder / "known.toml").write_text(text)
    digest = known_run_hash(folder)
    assert digest is not None
    with pytest.raises(ValueError, match="by hand"):
        confirm_known_run(load_suite(root), "t1", "good", digest=digest)
    assert (folder / "known.toml").read_text() == text
