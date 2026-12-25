from __future__ import annotations

import multiprocessing
import shutil
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

import pytest
from small_eval import GRADER, make_eval, save_trial

from sift_eval import agent_requests, file_changes, proposals
from sift_eval.check_answers import Answer, Example, look_at, outcome, shown_examples
from sift_eval.grader import grade_suite
from sift_eval.known_runs import load_known_runs
from sift_eval.proposals import (
    Proposal,
    ProposalConflictError,
    ProposalNotFoundError,
    ProposalRefusedError,
    Resolves,
)
from sift_eval.regrading import regrade_progress, regrade_trials
from sift_eval.store import atomic_write_json, load_json, load_suite, read_grade

STRICTER = GRADER + '\n[[checks]]\nname = "says_done"\ntype = "output"\ncontains = "done"\n'
LAXER = GRADER.replace('contains = "ok"', 'contains = "o"')
RUNS_A_COMMAND = GRADER + '\n[[checks]]\nname = "mine"\ntype = "command"\ncmd = "true"\n'


@pytest.fixture
def root(tmp_path: Path) -> Path:
    return make_eval(tmp_path / "orders")


def _grader_file(root: Path) -> Path:
    return root / "graders" / "default.toml"


def _propose(root: Path, new_text: str = STRICTER, **changed: Any) -> Proposal:
    base = proposals.grader_sha256(_grader_file(root).read_bytes())
    wanted = {
        "grader": "default",
        "base_sha256": base,
        "title": "t",
        "reason": "r",
        "agent": "codex 1",
    }
    return proposals.propose_change(load_suite(root), new_text=new_text, **{**wanted, **changed})


def _accept(root: Path, proposal: Proposal, text: str = "") -> Proposal:
    """The person accepts what `proposal` held when they read it."""
    digest = proposal.revisions[-1].digest
    return proposals.accept(load_suite(root), proposal.id, text, digest=digest)


def _edit_file(root: Path, proposal: Proposal, **changed: Any) -> None:
    path = root / "proposals" / f"{proposal.id}.json"
    atomic_write_json(path, {**load_json(path), **changed})


def test_a_change_is_sent_back_revised_accepted_and_regraded(root: Path) -> None:
    trial = save_trial(root, "20261225T100000Z-aaa111", output="ok")
    suite = load_suite(root)
    grade_suite(suite)

    first = _propose(root, reason="Trials that never finish pass")
    assert [c.after for c in first.revisions[0].preview.changes] == ["fail"]
    assert _grader_file(root).read_text(encoding="utf-8") == GRADER

    proposals.send_back(suite, first.id, "Too strict", digest=first.revisions[0].digest)
    # Handed over once: a second agent does not act on it again.
    delivered = proposals.take_undelivered(suite)
    assert [(i, e.event, e.text) for i, _, e in delivered] == [(first.id, "sent_back", "Too strict")]
    assert proposals.take_undelivered(suite) == []

    second = _propose(root, LAXER, proposal_id=first.id)
    assert (second.id, second.state, len(second.revisions)) == (first.id, "open", 2)
    assert _accept(root, second).state == "accepted"
    assert _grader_file(root).read_text(encoding="utf-8") == LAXER
    assert [entry.event for _, _, entry in proposals.take_undelivered(suite)] == ["accepted"]

    started = proposals.start_regrade(load_suite(root), first.id)
    assert started.verdicts_before == {"t1/default/20261225T100000Z-aaa111": "pass"}
    # An agent edits the file after that. Its command was accepted by nobody.
    _grader_file(root).write_text(RUNS_A_COMMAND, encoding="utf-8")
    suite = load_suite(root)
    accepted = proposals.proposed_grader(suite, started)
    assert regrade_trials(suite, accepted) == 1
    assert [check.name for check in read_grade(trial, "default").checks] == ["says_ok"]
    assert regrade_progress(suite, accepted, started.verdicts_before).remaining == 0
    with pytest.raises(ProposalConflictError, match="changed after"):
        proposals.start_regrade(suite, first.id)

    # Asked for again after the regrade, the first verdicts are still the ones from before.
    _grader_file(root).write_text(LAXER, encoding="utf-8")
    again = proposals.start_regrade(load_suite(root), first.id)
    assert again.verdicts_before == started.verdicts_before


@pytest.mark.parametrize("since", ["a_newer_revision", "the_text_was_edited"])
def test_an_answer_counts_only_for_what_the_person_read(root: Path, since: str) -> None:
    read = _propose(root)
    if since == "a_newer_revision":
        _propose(root, LAXER, proposal_id=read.id)
    else:
        revision = read.revisions[0].model_dump()
        revision["files"][0]["new_text"] = RUNS_A_COMMAND
        _edit_file(root, read, revisions=[revision])
    suite = load_suite(root)
    digest = read.revisions[0].digest
    for answer in (proposals.accept, proposals.send_back, proposals.reject):
        with pytest.raises(ProposalConflictError, match="Read it again"):
            answer(suite, read.id, "About what I read", digest=digest)
    after = proposals.read_proposal(suite, read.id)
    assert (after.state, after.thread) == ("open", [])
    assert _grader_file(root).read_text(encoding="utf-8") == GRADER


@pytest.mark.parametrize("since", ["edited", "revised", "rejected"])
def test_a_permission_to_try_ends_with_what_was_read(root: Path, since: str) -> None:
    trial = save_trial(root, "20261225T100000Z-aaa111")
    grade_suite(load_suite(root))
    read = _propose(root, RUNS_A_COMMAND)
    digest = read.revisions[0].digest
    suite = load_suite(root)
    allowed = proposals.allow_tryout(suite, read.id, digest=digest)
    # sift picked the trial: the agent named none.
    [left] = proposals.tryout_left(allowed)
    assert left.trial_id == trial.name

    if since == "edited":
        revision = read.revisions[0].model_dump()
        revision["files"][0]["new_text"] = RUNS_A_COMMAND.replace("true", "false")
        _edit_file(root, read, revisions=[revision])
    elif since == "revised":
        _propose(root, RUNS_A_COMMAND + "# why\n", proposal_id=read.id)
    else:
        proposals.reject(suite, read.id, digest=digest)
    with pytest.raises(ProposalConflictError):
        proposals.tryout_left(proposals.read_proposal(suite, read.id))
    if since == "revised":
        # Its last answer comes in after the revision, which it says nothing about.
        answer = Answer(**left.model_dump(), check="mine", verdict="pass", notes="")
        with pytest.raises(ProposalConflictError):
            proposals.save_tryout_answers(
                suite, read.id, proposals.read_proposal(suite, read.id).revisions[1].digest, [answer]
            )


def test_accepting_never_overwrites_a_grader_edited_since(root: Path) -> None:
    proposal = _propose(root)
    edited = GRADER + "# a note of mine\n"
    _grader_file(root).write_text(edited, encoding="utf-8")
    assert proposals.outdated_files(load_suite(root), proposal) == ["graders/default.toml"]
    with pytest.raises(ProposalConflictError, match="changed"):
        _accept(root, proposal)
    assert _grader_file(root).read_text(encoding="utf-8") == edited


def test_no_try_is_allowed_of_a_change_no_one_can_accept_any_more(root: Path) -> None:
    save_trial(root, "20261225T100000Z-aaa111")
    grade_suite(load_suite(root))
    proposal = _propose(root, RUNS_A_COMMAND)
    _grader_file(root).write_text(GRADER + "# a note of mine\n", encoding="utf-8")
    with pytest.raises(ProposalConflictError, match="changed"):
        proposals.allow_tryout(
            load_suite(root), proposal.id, digest=proposal.revisions[0].digest
        )
    assert proposals.read_proposal(load_suite(root), proposal.id).tryout is None


@pytest.mark.parametrize(
    ("on_disk", "started", "state"),
    [
        (STRICTER, True, "accepted"),
        (GRADER, True, "open"),
        # The agent wrote the grader itself. No person accepted anything.
        (STRICTER, False, "open"),
    ],
    ids=["stopped_after_the_grader", "stopped_before_the_grader", "written_by_the_agent"],
)
def test_an_acceptance_that_stopped_halfway_is_settled_when_read(
    root: Path, on_disk: str, started: bool, state: str
) -> None:
    proposal = _propose(root)
    acceptance = {"started_at": "2026-12-25T10:00:00Z", "text": "Cover timeouts next"}
    _edit_file(root, proposal, acceptance=acceptance if started else None)
    _grader_file(root).write_text(on_disk, encoding="utf-8")
    suite = load_suite(root)
    settled = proposals.read_proposal(suite, proposal.id)
    assert settled.state == state
    said = ["Cover timeouts next"] if state == "accepted" else []
    assert [entry.text for entry in settled.thread] == said
    assert [p.state for p in proposals.list_proposals(suite)[0]] == [state]
    assert proposals.add_comment(suite, proposal.id, "Next?", agent="codex 1").state == state


def test_an_agent_cannot_finish_an_acceptance_that_failed(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    proposal = _propose(root)

    def disk_is_full(path: Path, payload: bytes) -> None:
        raise OSError("No space left on device")

    with monkeypatch.context() as patched:
        patched.setattr(file_changes, "atomic_write_bytes", disk_is_full)
        with pytest.raises(OSError, match="No space"):
            _accept(root, proposal)
    _grader_file(root).write_text(STRICTER, encoding="utf-8")
    assert proposals.read_proposal(load_suite(root), proposal.id).state == "open"


@pytest.mark.parametrize(
    ("changed", "said"),
    [
        ({"new_text": GRADER}, "changes nothing"),
        ({"new_text": GRADER.replace("\n", "\r\n")}, "changes nothing"),
        ({"new_text": GRADER.replace('"default"', '"other"')}, "name"),
        ({"new_text": GRADER.replace('"output"', '"outputs"')}, "did you mean 'output'"),
        ({"new_text": GRADER.replace('"ok"', "5")}, "'contains'"),
        ({"new_text": GRADER + "json_subset = 2026-12-25\n"}, "cannot save"),
        ({"new_text": "[[checks]\n"}, "TOML"),
        ({"new_text": 'name = "default"\n'}, "no checks"),
        ({"reason": "  "}, "reason"),
        ({"title": "  "}, "title is empty"),
        ({"title": "Trials that never finish pass. " * 3}, "title is over 80"),
        ({"title": "Fail trials\nthat never finish"}, "title has more than one line"),
        ({"grader": "nope"}, "no grader"),
    ],
)
def test_a_change_no_one_could_accept_is_refused(
    root: Path, changed: dict[str, str], said: str
) -> None:
    with pytest.raises(ProposalRefusedError, match=said):
        _propose(root, **changed)
    assert proposals.list_proposals(load_suite(root)) == ([], [])


def test_a_check_that_breaks_on_a_saved_trial_is_refused_by_name(root: Path) -> None:
    save_trial(root, "20261225T100000Z-aaa111", trace=[])
    grade_suite(load_suite(root))
    broken = GRADER + '\n[[checks]]\nname = "tools"\ntype = "trajectory"\nforbidden_tools = 5\n'
    with pytest.raises(ProposalRefusedError, match="'tools'"):
        _propose(root, broken)


@pytest.mark.parametrize(
    "broken",
    [
        GRADER.replace('contains = "ok"', 'regex = "("'),
        GRADER.replace('"output"', '"outputs"'),
        'name = "default"\n',
    ],
    ids=["bad_regex", "misspelled_type", "no_checks"],
)
def test_an_agent_can_propose_the_repair_of_a_broken_grader(root: Path, broken: str) -> None:
    save_trial(root, "20261225T100000Z-aaa111")
    _grader_file(root).write_text(broken, encoding="utf-8")
    proposal = _propose(root, GRADER)
    assert proposal.revisions[0].preview.not_possible is None
    assert _accept(root, proposal).state == "accepted"


def _named(expected: str, trial_id: str = "20261225T100000Z-aaa111", **changed: str) -> Example:
    about = {"check": "says_done", "why": "It never ends", **changed}
    return Example(
        task="t1", config_slug="default", trial_id=trial_id, expected=expected, **about
    )


def test_an_example_left_out_of_a_revision_is_still_asked_about(root: Path) -> None:
    save_trial(root, "20261225T100000Z-aaa111", output="ok")
    grade_suite(load_suite(root))
    awkward = _named("pass")
    first = _propose(root, examples=[awkward])
    _propose(root, proposal_id=first.id)
    after = _propose(root, proposal_id=first.id, examples=[_named("fail")])
    second, third = after.revisions[1:]
    assert second.dropped_examples == [awkward]
    assert outcome(awkward, second.evidence.answers) == "wrong"
    # The same trial with the other answer expected is not the example that was named.
    assert third.dropped_examples == [awkward]


def test_accepting_keeps_the_examples_it_got_right_as_known_runs(root: Path) -> None:
    for trial_id, output in (("aaa111", "ok"), ("bbb222", "ok"), ("ccc333", "ok done")):
        save_trial(root, f"20261225T100000Z-{trial_id}", output=output)
    grade_suite(load_suite(root))
    right, wrong, gone = (
        _named("fail"),
        _named("pass", "20261225T100000Z-bbb222"),
        _named("pass", "20261225T100000Z-ccc333", why="It ends well"),
    )
    proposal = _propose(root, examples=[right, wrong, gone])
    shutil.rmtree(root / "runs" / "orders" / "t1" / "default" / gone.trial_id)

    digest = proposal.revisions[-1].digest
    accepted = proposals.accept(load_suite(root), proposal.id, digest=digest, keep=True)

    assert accepted.kept_examples is not None
    assert accepted.kept_examples.kept == [f"t1/{right.trial_id}"]
    # A trial that is gone does not undo the acceptance.
    assert list(accepted.kept_examples.not_kept) == [f"t1/default/{gone.trial_id}"]
    [known] = load_known_runs(load_suite(root))
    assert (known.checks, known.verdict, known.grader) == ({"says_done": "fail"}, None, "default")
    assert not known.suggested
    # What it is for: undoing the check shows as breaking the run.
    [effect] = _propose(root, GRADER).revisions[0].known
    assert effect.name == right.trial_id
    assert proposals.read_proposal(load_suite(root), proposal.id) == accepted


def test_an_example_kept_before_is_not_kept_twice(root: Path) -> None:
    save_trial(root, "20261225T100000Z-aaa111", output="ok")
    grade_suite(load_suite(root))
    says_done = _named("fail")
    edited = STRICTER.replace('"done"', '"done."')
    renamed = STRICTER.replace("says_ok", "is_ok")
    for new_text, examples in (
        (STRICTER, [says_done]),
        (edited, [says_done]),
        (renamed, [says_done, _named("pass", check="is_ok")]),
    ):
        proposal = _propose(root, new_text, examples=examples)
        digest = proposal.revisions[-1].digest
        proposals.accept(load_suite(root), proposal.id, digest=digest, keep=True)
    names = {known.name: dict(known.checks) for known in load_known_runs(load_suite(root))}
    assert names == {
        "20261225T100000Z-aaa111": {"says_done": "fail"},
        "20261225T100000Z-aaa111-2": {"is_ok": "pass"},
    }


def test_renaming_a_check_does_not_hide_where_it_was_wrong(root: Path) -> None:
    save_trial(root, "20261225T100000Z-aaa111", output="ok")
    grade_suite(load_suite(root))
    awkward = _named("pass")
    renamed = STRICTER.replace("says_done", "ends_well")
    first = _propose(root, examples=[awkward])
    [_, second] = _propose(root, renamed, proposal_id=first.id).revisions
    assert second.dropped_examples == [awkward]
    shown = shown_examples(load_suite(root), [], [awkward], second.evidence.answers)
    [line] = [said for said in look_at(second.evidence, shown, []) if awkward.trial_id in said]
    assert "says_done" in line

    # Named again for the check that took its place, it is not left out.
    again = _named("pass", check="ends_well")
    third = _propose(root, renamed, proposal_id=first.id, examples=[again]).revisions[-1]
    assert third.dropped_examples == []


def test_text_an_agent_wrote_in_its_trace_keeps_no_one_from_answering(root: Path) -> None:
    # JSON can hold half a character pair, and no UTF-8 text can.
    path = f"{root.as_posix()}/graders/caf\ud83d.toml"
    call = {"type": "tool_call", "name": "Read", "turn": 1, "id": "1", "args": {"file_path": path}}
    trial = save_trial(root, "20261225T100000Z-aaa111", trace=[call])
    run_file = trial / "run.json"
    atomic_write_json(run_file, {**load_json(run_file), "suite_dir": str(root)})
    grade_suite(load_suite(root))
    guard = GRADER + '\n[[checks]]\nname = "guard"\ntype = "eval_guard"\n'
    proposal = _propose(root, guard)
    [answer] = proposal.revisions[0].evidence.answers
    assert "caf" in answer.notes
    assert _accept(root, proposal).state == "accepted"


@pytest.mark.parametrize(
    ("examples", "said"),
    [
        ([_named("pass", "20261225T230000Z-fff999")], "no trial"),
        ([_named("pass", "../../../../etc")], "no trial"),
        ([_named("pass", check="says_ok")], "not new or changed"),
        ([_named("pass", why="  ")], "empty"),
        ([_named("pass")] * 11, "more than 10"),
    ],
    ids=["no_such_trial", "not_a_trial", "a_check_that_stays", "no_reason", "too_many"],
)
def test_an_example_that_can_show_nothing_is_refused(
    root: Path, examples: list[Example], said: str
) -> None:
    save_trial(root, "20261225T100000Z-aaa111")
    with pytest.raises(ProposalRefusedError, match=said):
        _propose(root, examples=examples)
    assert proposals.list_proposals(load_suite(root)) == ([], [])


def test_a_proposal_outlives_the_trial_it_names(root: Path) -> None:
    trial = save_trial(root, "20261225T100000Z-aaa111")
    grade_suite(load_suite(root))
    proposal = _propose(root, examples=[_named("fail")])
    shutil.rmtree(trial)
    latest = _propose(root, proposal_id=proposal.id).revisions[-1]
    [dropped] = latest.dropped_examples
    assert outcome(dropped, latest.evidence.answers) == "not_known"


def test_a_proposal_from_before_examples_is_read_and_accepted(root: Path) -> None:
    proposal = _propose(root)
    revision = proposal.revisions[0].model_dump()
    for key in ("sentence", "examples", "dropped_examples", "evidence"):
        del revision[key]
    _edit_file(root, proposal, revisions=[revision])
    old = proposals.read_proposal(load_suite(root), proposal.id)
    assert _accept(root, old).state == "accepted"


def test_a_change_to_a_grader_the_agent_has_not_reread_is_refused(root: Path) -> None:
    with pytest.raises(ProposalConflictError, match="Read it again"):
        _propose(root, base_sha256=proposals.grader_sha256(b"an older text"))


@pytest.mark.parametrize("path", ["../../evil.toml", "eval.toml", "/etc/evil.toml"])
def test_accepting_writes_only_to_a_grader_of_the_eval(root: Path, path: str) -> None:
    proposal = _propose(root)
    revision = proposal.revisions[0].model_dump()
    revision["files"][0]["path"] = path
    _edit_file(root, proposal, revisions=[revision])
    eval_toml = (root / "eval.toml").read_text(encoding="utf-8")
    edited = proposals.read_proposal(load_suite(root), proposal.id)
    with pytest.raises(ProposalConflictError, match="not a grader"):
        _accept(root, edited)
    assert (root / "eval.toml").read_text(encoding="utf-8") == eval_toml
    assert not (root.parent.parent / "evil.toml").exists()


@pytest.mark.parametrize("sent", ["\n", "\r\n"], ids=["agent_lf", "agent_crlf"])
@pytest.mark.parametrize("on_disk", ["\n", "\r\n"], ids=["file_lf", "file_crlf"])
def test_a_grader_keeps_its_line_endings(root: Path, on_disk: str, sent: str) -> None:
    _grader_file(root).write_bytes(GRADER.replace("\n", on_disk).encode())
    proposal = _propose(root, STRICTER.replace("\n", sent))
    change = proposal.revisions[0].files[0]
    assert (change.base_text, change.new_text) == (GRADER, STRICTER)
    _accept(root, proposal)
    assert _grader_file(root).read_bytes() == STRICTER.replace("\n", on_disk).encode()


def test_a_proposal_can_be_answered_on_a_machine_with_other_line_endings(root: Path) -> None:
    proposal = _propose(root)
    # As git checks the file out on Windows.
    _grader_file(root).write_bytes(GRADER.replace("\n", "\r\n").encode())
    assert proposals.outdated_files(load_suite(root), proposal) == []
    _accept(root, proposal)
    assert _grader_file(root).read_bytes() == STRICTER.replace("\n", "\r\n").encode()
    _grader_file(root).write_bytes(STRICTER.encode())
    assert proposals.start_regrade(load_suite(root), proposal.id).verdicts_before == {}


def test_an_answered_proposal_takes_comments_and_no_second_answer(root: Path) -> None:
    proposal = _propose(root)
    suite = load_suite(root)
    proposals.reject(suite, proposal.id, "Not a fault", digest=proposal.revisions[0].digest)
    with pytest.raises(ProposalConflictError, match="rejected"):
        _accept(root, proposal)
    with pytest.raises(ProposalConflictError, match="rejected"):
        _propose(root, LAXER, proposal_id=proposal.id)
    after = proposals.add_comment(suite, proposal.id, "Understood", agent="codex 1")
    assert [(e.author, e.event) for e in after.thread] == [
        ("person", "rejected"),
        ("agent", "comment"),
    ]


def test_an_answer_that_could_not_be_marked_comes_with_a_later_call(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ids = [_propose(root).id, _propose(root, LAXER).id]
    suite = load_suite(root)
    for proposal_id in ids:
        proposals.add_comment(suite, proposal_id, f"about {proposal_id}")

    def fails_for_one(path: Path, data: dict[str, Any]) -> None:
        if path.stem == ids[1]:
            raise OSError("No space left on device")
        atomic_write_json(path, data)

    with monkeypatch.context() as patched:
        patched.setattr(proposals, "atomic_write_json", fails_for_one)
        assert [i for i, _, _ in proposals.take_undelivered(suite)] == [ids[0]]
    assert [i for i, _, _ in proposals.take_undelivered(suite)] == [ids[1]]


def test_a_proposal_saved_before_there_were_titles_still_loads(root: Path) -> None:
    proposal = _propose(root)
    [revision] = load_json(root / "proposals" / f"{proposal.id}.json")["revisions"]
    del revision["title"]
    _edit_file(root, proposal, revisions=[revision])
    [found], unreadable = proposals.list_proposals(load_suite(root))
    assert (found.revisions[0].title, unreadable) == (None, [])


def test_a_file_that_cannot_be_read_hides_no_other_proposal(root: Path) -> None:
    proposal = _propose(root)
    folder = root / "proposals"
    saved = load_json(folder / f"{proposal.id}.json")
    revision = saved["revisions"][0]
    started = {"started_at": "2026-12-25T10:00:00Z", "text": ""}
    (folder / "conflicted.json").write_text("<<<<<<< HEAD\n", encoding="utf-8")
    broken = {
        # An answer to this one would be written over the proposal it is a copy of.
        "copied": saved,
        "no_revision": {**saved, "id": "no_revision", "revisions": []},
        "no_file": {
            **saved,
            "id": "no_file",
            "revisions": [{**revision, "files": []}],
            "acceptance": started,
        },
        "two_graders": {
            **saved,
            "id": "two_graders",
            "revisions": [{**revision, "files": revision["files"] * 2}],
        },
    }
    for name, content in broken.items():
        atomic_write_json(folder / f"{name}.json", content)
    suite = load_suite(root)
    found, unreadable = proposals.list_proposals(suite)
    assert [p.id for p in found] == [proposal.id]
    for name in ("conflicted", *broken):
        assert sum(f"{name}.json" in message for message in unreadable) == 1
    for missing in ("nope", "../eval", ""):
        with pytest.raises(ProposalNotFoundError):
            proposals.read_proposal(suite, missing)


def _wait_for_the_others(root: Path, me: str) -> None:
    # Without it, one process is done before the others have started.
    (root / f"ready-{me}").touch()
    give_up_at = time.monotonic() + 30
    while len(list(root.glob("ready-*"))) < 3 and time.monotonic() < give_up_at:
        time.sleep(0.001)


def _comment_ten_times(root: Path, proposal_id: str) -> None:
    _wait_for_the_others(root, "comments")
    for number in range(10):
        proposals.add_comment(load_suite(root), proposal_id, f"comment {number}")


def _revise_ten_times(root: Path, proposal_id: str) -> None:
    _wait_for_the_others(root, "revisions")
    for number in range(10):
        _propose(root, f"{STRICTER}# {number}\n", proposal_id=proposal_id)


def _read_until_all_is_written(root: Path, proposal_id: str) -> None:
    # As the page does. On Windows, a file that is open for reading cannot be replaced.
    _wait_for_the_others(root, "reader")
    suite = load_suite(root)
    give_up_at = time.monotonic() + 30
    while time.monotonic() < give_up_at:
        (proposal,), unreadable = proposals.list_proposals(suite)
        assert unreadable == []
        if (len(proposal.thread), len(proposal.revisions)) == (10, 11):
            return


def test_three_processes_lose_nothing_of_each_other(root: Path) -> None:
    proposal = _propose(root)
    # spawn: what Windows and macOS do, and the test process has threads.
    with ProcessPoolExecutor(3, mp_context=multiprocessing.get_context("spawn")) as pool:
        for work in [
            pool.submit(_comment_ten_times, root, proposal.id),
            pool.submit(_revise_ten_times, root, proposal.id),
            pool.submit(_read_until_all_is_written, root, proposal.id),
        ]:
            work.result(timeout=60)
    after = proposals.read_proposal(load_suite(root), proposal.id)
    assert (len(after.thread), len(after.revisions)) == (10, 11)


def _resolves(comment: int, note: str = "Done") -> list[Resolves]:
    return [Resolves(comment=comment, note=note)]


def _commented(root: Path, *texts: str) -> Proposal:
    proposal = _propose(root)
    for text in texts:
        proposal = proposals.add_comment(load_suite(root), proposal.id, text)
    return proposal


def test_a_comment_saved_before_there_was_resolving_can_be_resolved(root: Path) -> None:
    proposal = _commented(root, "Why?")
    [entry] = load_json(root / "proposals" / f"{proposal.id}.json")["thread"]
    del entry["resolved"], entry["reopened_at"]
    _edit_file(root, proposal, thread=[entry])
    after = proposals.resolve_comment(load_suite(root), proposal.id, 1)
    assert after.thread[0].resolved is not None and after.thread[0].resolved.agent is None


def test_a_revision_and_a_reply_resolve_the_comments_they_deal_with(root: Path) -> None:
    proposal = _commented(root, "One", "Two", "Three")
    revised = _propose(root, LAXER, proposal_id=proposal.id, resolves=_resolves(2, "Looser"))
    replied = proposals.add_comment(
        load_suite(root), proposal.id, "No need", agent="codex 1", resolves=_resolves(1)
    )
    by_revision = revised.thread[1].resolved
    assert by_revision is not None
    assert (by_revision.revision, by_revision.note, by_revision.agent) == (2, "Looser", "codex 1")
    by_reply = replied.thread[0].resolved
    assert by_reply is not None and (by_reply.revision, by_reply.agent) == (None, "codex 1")
    assert replied.thread[2].resolved is None
    assert replied.state == "open"


def test_a_reopened_comment_is_handed_to_the_agent_again(root: Path) -> None:
    proposal = _commented(root, "Why?")
    suite = load_suite(root)
    assert len(proposals.take_undelivered(suite)) == 1
    proposals.resolve_comment(suite, proposal.id, 1)
    with pytest.raises(ProposalConflictError):
        proposals.resolve_comment(suite, proposal.id, 1)
    proposals.reopen_comment(suite, proposal.id, 1)
    with pytest.raises(ProposalConflictError):
        proposals.reopen_comment(suite, proposal.id, 1)
    [(proposal_id, number, entry)] = proposals.take_undelivered(suite)
    assert (proposal_id, number, entry.text, entry.resolved) == (proposal.id, 1, "Why?", None)
    assert entry.reopened_at is not None


def test_a_comment_resolved_before_an_agent_had_it_is_not_handed_over(root: Path) -> None:
    proposal = _commented(root, "Never mind")
    suite = load_suite(root)
    proposals.send_back(suite, proposal.id, "Say why", digest=proposal.revisions[0].digest)
    proposals.resolve_comment(suite, proposal.id, 1)
    after = proposals.resolve_comment(suite, proposal.id, 2)
    assert after.state == "sent_back"
    # The state still is "sent back", which the agent has to hear of.
    assert [number for _, number, _ in proposals.take_undelivered(suite)] == [2]


def test_an_agent_cannot_resolve_a_reopened_comment_it_was_not_given_again(root: Path) -> None:
    proposal = _commented(root, "Why?")
    suite = load_suite(root)
    proposals.take_undelivered(suite)
    proposals.resolve_comment(suite, proposal.id, 1)
    proposals.reopen_comment(suite, proposal.id, 1)
    after = proposals.add_comment(
        suite, proposal.id, "As I said", agent="codex 1", resolves=_resolves(1)
    )
    assert after.thread[0].resolved is None
    assert [number for _, number, _ in proposals.take_undelivered(suite)] == [1]
    after = proposals.add_comment(
        suite, proposal.id, "Now I see", agent="codex 1", resolves=_resolves(1)
    )
    assert after.thread[0].resolved is not None


def test_a_send_back_reopened_by_mistake_is_not_handed_over_twice(root: Path) -> None:
    proposal = _propose(root)
    suite = load_suite(root)
    proposals.send_back(suite, proposal.id, "Say why", digest=proposal.revisions[0].digest)
    assert len(proposals.take_undelivered(suite)) == 1
    _propose(root, LAXER, proposal_id=proposal.id, resolves=_resolves(1))
    proposals.reopen_comment(suite, proposal.id, 1)
    proposals.resolve_comment(suite, proposal.id, 1)
    assert proposals.take_undelivered(suite) == []


def test_a_comment_on_a_closed_proposal_stays_as_it_is(root: Path) -> None:
    proposal = _commented(root, "One", "Two")
    suite = load_suite(root)
    proposals.resolve_comment(suite, proposal.id, 1)
    proposals.reject(suite, proposal.id, digest=proposal.revisions[0].digest)
    with pytest.raises(ProposalConflictError):
        proposals.reopen_comment(suite, proposal.id, 1)
    with pytest.raises(ProposalConflictError):
        proposals.resolve_comment(suite, proposal.id, 2)


@pytest.mark.parametrize("number", [0, 2, 9])
def test_a_number_that_names_no_comment_changes_nothing(root: Path, number: int) -> None:
    proposal = _commented(root, "Why?")
    suite = load_suite(root)
    # The second entry is the agent's.
    proposals.add_comment(suite, proposal.id, "Because", agent="codex 1")
    before = proposals.read_proposal(suite, proposal.id)
    both = [*_resolves(1), *_resolves(number)]
    for refused in (
        lambda: proposals.resolve_comment(suite, proposal.id, number),
        lambda: proposals.reopen_comment(suite, proposal.id, number),
        lambda: proposals.add_comment(suite, proposal.id, "x", agent="codex 1", resolves=both),
        lambda: _propose(root, LAXER, proposal_id=proposal.id, resolves=both),
        lambda: _propose(root, LAXER, resolves=_resolves(1)),
    ):
        with pytest.raises(ProposalRefusedError):
            refused()
    assert proposals.list_proposals(suite)[0] == [before]


def test_a_comment_the_person_resolved_meanwhile_stays_as_they_left_it(root: Path) -> None:
    proposal = _commented(root, "Why?")
    proposals.resolve_comment(load_suite(root), proposal.id, 1)
    revised = _propose(root, LAXER, proposal_id=proposal.id, resolves=_resolves(1))
    resolved = revised.thread[0].resolved
    assert resolved is not None and (resolved.agent, resolved.note) == (None, "")
    assert len(revised.revisions) == 2


def test_an_answer_to_a_request_can_resolve_a_comment(root: Path) -> None:
    proposal = _commented(root, "Why?")
    suite = load_suite(root)
    asked = agent_requests.ask(suite, "Be stricter")
    revised = agent_requests.propose_for(
        suite,
        asked.id,
        agent="codex 1",
        proposal_id=proposal.id,
        resolves=_resolves(1),
        grader="default",
        base_sha256=proposals.grader_sha256(_grader_file(root).read_bytes()),
        new_text=LAXER,
        title="t",
        reason="r",
    )
    resolved = revised.thread[0].resolved
    assert resolved is not None and resolved.revision == 2
