from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pytest
from pydantic import TypeAdapter
from small_eval import GRADER, make_eval, save_trial
from test_serve import _request, _running_server

from sift_eval import api_models as models
from sift_eval import proposals
from sift_eval.check_answers import Answer, Example
from sift_eval.grader import grade_suite
from sift_eval.known_runs import add_known_run
from sift_eval.proposals import Proposal
from sift_eval.regrading import regrade_trials
from sift_eval.store import atomic_write_json, file_lock, load_suite

STRICTER = GRADER + '\n[[checks]]\nname = "says_done"\ntype = "output"\ncontains = "done"\n'
BASE = "/api/evals/orders/proposals"


@pytest.fixture
def root(tmp_path: Path) -> Path:
    root = make_eval(tmp_path / "orders")
    save_trial(root, "20261225T100000Z-aaa111", output="ok")
    grade_suite(load_suite(root))
    return root


def _grader_file(root: Path) -> Path:
    return root / "graders" / "default.toml"


def _propose(
    root: Path, new_text: str = STRICTER, proposal_id: str | None = None, **more: Any
) -> Proposal:
    return proposals.propose_change(
        load_suite(root),
        grader="default",
        base_sha256=proposals.grader_sha256(_grader_file(root).read_bytes()),
        new_text=new_text,
        title="Fail trials that never finish",
        reason="Trials that never finish pass",
        agent="codex 0.179.0",
        proposal_id=proposal_id,
        **more,
    )


def _get(addr: tuple[str, int], path: str) -> tuple[int, Any]:
    status, _, body = _request(addr, path)
    return status, json.loads(body)


def _post(addr: tuple[str, int], path: str, body: dict[str, Any], **more: Any) -> tuple[int, Any]:
    status, _, answer = _request(addr, path, method="POST", body=body, **more)
    return status, json.loads(answer)


def _matches(model: type, answer: Any) -> None:
    TypeAdapter(model).validate_python(answer, strict=True)


def test_a_person_reads_a_proposal_answers_it_and_sees_the_regrade(root: Path) -> None:
    proposal = _propose(root)
    one = f"{BASE}/{proposal.id}"
    with _running_server(root) as addr:
        _, listed = _get(addr, BASE)
        _matches(models.ProposalList, listed)
        [entry] = listed["proposals"]
        assert (entry["id"], entry["state"], entry["verdict_changes"]) == (proposal.id, "open", 1)
        assert (entry["compared"], entry["pass_to_fail"], entry["fail_to_pass"]) == (1, 1, 0)
        assert entry["updated_at"] == proposal.revisions[0].created_at
        assert entry["answer_text"] is None
        assert entry["title"] == "Fail trials that never finish"
        assert _get(addr, "/api/evals")[1]["evals"][0]["open_proposals"] == 1

        _, shown = _get(addr, one)
        _matches(models.ProposalDetail, shown)
        first = shown["revisions"][0]
        assert first["files"][0]["diff"].split("\n")[-1] == '+contains = "done"'
        assert shown["regrade_scope"]["trials"] == 1

        status, commented = _post(addr, f"{one}/comment", {"text": "Which trial?"})
        assert (status, commented["state"]) == (200, "open")
        assert commented["thread"][0]["delivered_at"] is None
        [entry] = _get(addr, BASE)[1]["proposals"]
        assert entry["updated_at"] == commented["thread"][0]["at"]
        proposals.take_undelivered(load_suite(root))
        assert _get(addr, one)[1]["thread"][0]["delivered_at"] is not None

        sent_back = {"text": "Say why", "digest": first["digest"]}
        assert _post(addr, f"{one}/send-back", sent_back)[1]["state"] == "sent_back"
        assert _get(addr, "/api/evals")[1]["evals"][0]["open_proposals"] == 0
        _post(addr, f"{one}/comment", {"text": "Take your time"})
        assert _get(addr, BASE)[1]["proposals"][0]["answer_text"] == "Say why"
        _propose(root, STRICTER + "# why\n", proposal.id)
        assert _get(addr, BASE)[1]["proposals"][0]["answer_text"] is None

        # The page still shows the first revision.
        status, refused = _post(addr, f"{one}/accept", {"digest": first["digest"]})
        assert (status, refused["code"]) == (409, "proposal_conflict")
        assert _grader_file(root).read_text(encoding="utf-8") == GRADER

        second = _get(addr, one)[1]["revisions"][1]
        keep = {"digest": second["digest"], "keep_examples": True}
        status, accepted = _post(addr, f"{one}/accept", keep)
        assert (status, accepted["state"], accepted["regrade_progress"]) == (200, "accepted", None)
        assert accepted["kept_examples"] == {"kept": [], "not_kept": {}}
        assert _grader_file(root).read_text(encoding="utf-8") == STRICTER + "# why\n"

        proposals.start_regrade(load_suite(root), proposal.id)
        assert _get(addr, one)[1]["regrade_progress"]["remaining"] == 1
        suite = load_suite(root)
        regrade_trials(suite, suite.graders["default"])
        done = _get(addr, one)[1]
        _matches(models.ProposalDetail, done)
        progress = done["regrade_progress"]
        assert (progress["remaining"], len(progress["changes"])) == (0, 1)

        # A later change of the same grader has a regrade of its own.
        later = _propose(root, GRADER)
        proposals.accept(load_suite(root), later.id, digest=later.revisions[0].digest)
        after = _get(addr, one)[1]
        assert (after["regrade_scope"], after["regrade_progress"]) == (None, None)


def test_a_person_sees_the_sentence_the_examples_and_what_they_said_of_them(root: Path) -> None:
    trial = root / "runs" / "orders" / "t1" / "default" / "20261225T100000Z-aaa111"
    review = {"reviewer": "ana", "verdict": "pass", "annotated_at": "2026-12-25T10:00:00Z"}
    atomic_write_json(trial / "grades" / "_human" / "ana.json", review)
    (root / "intent.md").write_text("A trial says\n  when it is done.\n", encoding="utf-8")
    example = Example(
        task="t1",
        config_slug="default",
        trial_id=trial.name,
        check="says_done",
        expected="fail",
        why="It never ends",
    )
    first = _propose(root, sentence="A trial says when it is done.", examples=[example])
    _propose(root, proposal_id=first.id)
    _propose(root, proposal_id=first.id, sentence="A trial ends")
    one = f"{BASE}/{first.id}"
    with _running_server(root) as addr:
        _, shown = _get(addr, one)
        _matches(models.ProposalDetail, shown)
        named, left_out, reworded = shown["revisions"]
        [seen] = named["examples"]
        assert (seen["outcome"], seen["reviews"]) == ("right", {"ana": "pass"})
        assert "ana" in " ".join(named["look_at"])
        assert [(e["outcome"], e["dropped"]) for e in left_out["examples"]] == [("right", True)]
        assert _get(addr, BASE)[1]["proposals"][0]["signs"] == len(reworded["look_at"]) > 0
        # A revision that says nothing about the sentence is still for the same one.
        assert [r["sentence_in_intent"] for r in (named, left_out, reworded)] == [True, True, False]

        shutil.rmtree(trial)
        [gone] = _get(addr, one)[1]["revisions"][0]["examples"]
        assert (gone["outcome"], gone["reviews"]) == ("right", {})


def test_a_known_run_that_breaks_counts_as_a_sign_and_is_told_once(root: Path) -> None:
    trial = root / "runs" / "orders" / "t1" / "default" / "20261225T100000Z-aaa111"
    for name, suggested in (("good", False), ("guess", True)):
        add_known_run(
            load_suite(root), name, trial, why="read it", verdict="pass", suggested=suggested
        )
    proposal = _propose(root)
    with _running_server(root) as addr:
        [shown] = _get(addr, f"{BASE}/{proposal.id}")[1]["revisions"]
        [entry] = _get(addr, BASE)[1]["proposals"]
    assert [(run["name"], run["effect"], run["suggested"]) for run in shown["known"]] == [
        ("good", "breaks", False),
        ("guess", "breaks", True),
    ]
    assert "known run" not in " ".join(shown["look_at"])
    assert entry["signs"] == len(shown["look_at"]) + 1
    # The suggested run breaks too, but no person confirmed its answer.
    assert entry["known_broken"] == 1


def test_a_person_allows_a_try_and_sees_its_answers_on_that_revision(root: Path) -> None:
    runs_a_command = GRADER + '\n[[checks]]\nname = "mine"\ntype = "command"\ncmd = "true"\n'
    trial = {"task": "t1", "config_slug": "default", "trial_id": "20261225T100000Z-aaa111"}
    example = Example(**trial, check="mine", expected="fail", why="w")
    proposal = _propose(root, runs_a_command, examples=[example])
    one = f"{BASE}/{proposal.id}"
    read = {"digest": proposal.revisions[0].digest}
    with _running_server(root) as addr:
        before = _get(addr, one)[1]
        assert before["tryout"] == {
        "trials": 1,
        "remaining": 1,
        "allowed_at": None,
        "nothing_done": None,
        "reference": None,
    }
        status, allowed = _post(addr, f"{one}/try", {**read, "text": "Go on"})
        _matches(models.ProposalDetail, allowed)
        assert (status, allowed["state"]) == (200, "open")
        assert allowed["thread"][0]["event"] == "try_allowed"
        assert allowed["tryout"]["allowed_at"] is not None
        # sift serve runs nothing itself.
        assert allowed["revisions"][0]["examples"][0]["outcome"] == "not_known"

        answer = Answer(**trial, check="mine", verdict="pass", notes="")
        proposals.save_tryout_answers(load_suite(root), proposal.id, read["digest"], [answer])
        _propose(root, runs_a_command + "# why\n", proposal.id, examples=[example])
        after = _get(addr, one)[1]
        _matches(models.ProposalDetail, after)
        assert after["tryout"] == before["tryout"]
        tried, untried = after["revisions"]
        assert tried["examples"][0]["outcome"] == "wrong"
        assert tried["evidence"]["answers"][0]["verdict"] == "pass"
        assert untried["examples"][0]["outcome"] == "not_known"
        status, refused = _post(addr, f"{one}/try", read)
        assert (status, refused["code"]) == (409, "proposal_conflict")

        # Its check needs no command, so it was run already.
        previewed = _propose(root)
        read = {"digest": previewed.revisions[0].digest}
        assert _get(addr, f"{BASE}/{previewed.id}")[1]["tryout"] is None
        status, refused = _post(addr, f"{BASE}/{previewed.id}/try", read)
        assert (status, refused["code"]) == (409, "proposal_conflict")


def test_an_answer_that_cannot_be_used_changes_nothing(root: Path) -> None:
    proposal = _propose(root)
    one = f"{BASE}/{proposal.id}"
    read = {"digest": proposal.revisions[0].digest}
    with _running_server(root) as addr:
        for path, body in (
            ("comment", {}),
            ("comment", {"text": "  "}),
            ("comment", {"text": ["a"]}),
            ("comment", {"text": "half \ud83d"}),
            ("send-back", read),
            ("send-back", {"text": "Say why"}),
            ("accept", {}),
            ("accept", {"digest": 1}),
            ("accept", {"digest": True}),
            ("accept", {**read, "keep_examples": "yes"}),
            ("reject", {}),
            ("try", {}),
        ):
            status, refused = _post(addr, f"{one}/{path}", body)
            assert (status, refused["code"]) == (400, "invalid_request"), (path, body)
        status, refused = _post(addr, f"{BASE}/20261225T100000Z-none/reject", read)
        assert (status, refused["code"]) == (404, "proposal_not_found")
        status, refused = _post(addr, f"{one}/accept", read, origin="https://example.com")
        assert (status, refused["code"]) == (403, "foreign_origin")
        assert proposals.read_proposal(load_suite(root), proposal.id) == proposal
        assert _grader_file(root).read_text(encoding="utf-8") == GRADER
        assert _post(addr, f"{one}/reject", read)[1]["state"] == "rejected"


def test_a_damaged_proposal_hides_no_other(root: Path) -> None:
    proposal = _propose(root)
    (root / "proposals" / "20261225T090000Z-half.json").write_text("{", encoding="utf-8")
    with _running_server(root) as addr:
        _, listed = _get(addr, BASE)
        assert [entry["id"] for entry in listed["proposals"]] == [proposal.id]
        assert "20261225T090000Z-half" in listed["unreadable"][0]
        status, refused = _get(addr, f"{BASE}/20261225T090000Z-half")
        assert (status, refused["code"]) == (500, "proposal_unreadable")


def test_a_grade_that_cannot_be_read_does_not_fail_an_answer_that_was_saved(root: Path) -> None:
    command = GRADER + '\n[[checks]]\nname = "tests"\ntype = "command"\ncmd = "pytest -q"\n'
    proposal = _propose(root, command)
    [grade] = root.glob("runs/**/grade.json")
    grade.write_text("{", encoding="utf-8")
    one = f"{BASE}/{proposal.id}"
    # The person still has to see what accepting allows to run.
    scope = {
        "trials": None,
        "commands": [{"check": "tests", "command": "pytest -q"}],
        "judge_checks": [],
    }
    with _running_server(root) as addr:
        assert _get(addr, one)[1]["regrade_scope"] == scope
        read = {"digest": proposal.revisions[0].digest}
        status, accepted = _post(addr, f"{one}/accept", read)
        assert (status, accepted["state"], accepted["regrade_scope"]) == (200, "accepted", scope)
        assert _get(addr, one)[0] == 200


def test_the_page_gets_the_graders_own_name_not_its_file_name(root: Path) -> None:
    strict = GRADER.replace('name = "default"', 'name = "main"')
    file = root / "graders" / "strict.toml"
    file.write_text(strict, encoding="utf-8", newline="\n")
    proposal = proposals.propose_change(
        load_suite(root),
        grader="main",
        base_sha256=proposals.grader_sha256(file.read_bytes()),
        new_text=strict + "# stricter\n",
        title="t",
        reason="r",
        agent="codex",
    )
    with _running_server(root) as addr:
        one = f"{BASE}/{proposal.id}"
        assert _get(addr, one)[1]["grader"] == "main"
        file.unlink()
        assert _get(addr, one)[1]["grader"] is None


def test_an_eval_whose_proposals_are_locked_hides_no_other_eval(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    make_eval(root.parent / "billing", name="billing")
    proposal = _propose(root)
    # What a server leaves behind that was killed while it accepted the proposal.
    file = root / "proposals" / f"{proposal.id}.json"
    saved = json.loads(file.read_text(encoding="utf-8"))
    saved["acceptance"] = {"started_at": "2026-12-25T10:00:00Z", "text": ""}
    file.write_text(json.dumps(saved), encoding="utf-8")
    monkeypatch.setattr(proposals, "_LOCK_WAIT_SECS", 0.1)
    with (
        file_lock(load_suite(root).runs_dir / ".proposals.lock"),
        _running_server(root.parent) as addr,
    ):
        status, listed = _get(addr, "/api/evals")
        assert (status, [entry["name"] for entry in listed["evals"]]) == (200, ["billing", "orders"])
        assert proposal.id in _get(addr, BASE)[1]["unreadable"][0]


def test_a_proposal_whose_grader_changed_or_is_gone_is_still_shown(root: Path) -> None:
    other = GRADER.replace('name = "default"', 'name = "other"')
    file = root / "graders" / "other.toml"
    file.write_text(other, encoding="utf-8", newline="\n")
    proposal = proposals.propose_change(
        load_suite(root),
        grader="other",
        base_sha256=proposals.grader_sha256(other.encode()),
        # Only the end of the last line differs, which a diff must not hide.
        new_text=other.rstrip("\n"),
        title="t",
        reason="r",
        agent="codex",
    )
    with _running_server(root) as addr:
        shown = _get(addr, f"{BASE}/{proposal.id}")[1]
        assert (shown["outdated"], shown["revisions"][0]["files"][0]["diff"] != "") == ([], True)
        file.write_text(other + "# mine\n", encoding="utf-8")
        assert _get(addr, f"{BASE}/{proposal.id}")[1]["outdated"] == ["graders/other.toml"]
        file.unlink()
        gone = _get(addr, f"{BASE}/{proposal.id}")[1]
        assert (gone["outdated"], gone["regrade_scope"]) == (["graders/other.toml"], None)


def test_a_person_resolves_a_comment_and_reopens_it(root: Path) -> None:
    proposal = _propose(root)
    one = f"{BASE}/{proposal.id}"
    proposals.add_comment(load_suite(root), proposal.id, "Why?")
    proposals.take_undelivered(load_suite(root))
    first = f"{one}/comments/1"
    with _running_server(root) as addr:
        status, _, body = _request(addr, f"{first}/resolve", method="POST")
        resolved = json.loads(body)
        _matches(models.ProposalDetail, resolved)
        assert (status, resolved["thread"][0]["resolved"]["agent"]) == (200, None)
        assert _post(addr, f"{first}/resolve", {})[0] == 409
        status, reopened = _post(addr, f"{first}/reopen", {})
        assert (status, reopened["thread"][0]["resolved"]) == (200, None)
        assert reopened["thread"][0]["reopened_at"] is not None
        assert _post(addr, f"{first}/reopen", {})[0] == 409
        for number in ("2", "0", "-1", "1.5", "one", "%20", "", "9" * 5000):
            status, refused = _post(addr, f"{one}/comments/{number}/resolve", {})
            assert (status, refused["code"]) == (400, "invalid_request"), number
        missing = f"{BASE}/20261225T100000Z-none/comments/1/resolve"
        assert _post(addr, missing, {})[0] == 404
        status, refused = _post(addr, f"{first}/resolve", {}, origin="https://example.com")
        assert (status, refused["code"]) == (403, "foreign_origin")
    saved = proposals.read_proposal(load_suite(root), proposal.id)
    assert saved.thread[0].resolved is None
