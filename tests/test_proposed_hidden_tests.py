"""Proposals that add or change the hidden tests of a task."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest
from small_eval import make_eval
from test_mcp_server import _with_agent

from sift_eval import file_changes, proposals
from sift_eval.check_answers import Example
from sift_eval.check_tryout import try_rest
from sift_eval.file_changes import file_sha256
from sift_eval.hidden_tests import HiddenTestFile, read_hidden_tests
from sift_eval.known_runs import add_known_run
from sift_eval.proposals import Proposal, ProposalConflictError, ProposalRefusedError
from sift_eval.runner import run_suite
from sift_eval.store import load_json, load_suite

PYTHON = Path(sys.executable).as_posix()
# In the workspace, in place of a test runner that finds the hidden files by their names.
RUN_ALL = """import pathlib
import runpy

for path in sorted(pathlib.Path().rglob("hidden_*.py")):
    runpy.run_path(str(path))
"""
GRADER = f"""name = "default"

[[checks]]
name = "tests"
type = "command"
cmd = "{PYTHON} run_all.py"
"""
OLD_TEST = "import app\n\nassert app.add(2, 3) == 5\n"
NEW_TEST = "import app\n\nassert app.add(4, 5) == 9\n"
BROKEN_TEST = "import app\n\nassert app.add(4, 5) == 10\n"
EMPTY_TEST = "import app\n\nassert True\n"
NEW_FILE = "tests/hidden_more.py"


@pytest.fixture
def root(tmp_path: Path) -> Path:
    fixture = tmp_path / "fixture"
    fixture.mkdir()
    _write(fixture / "app.py", "def add(a, b):\n    return a - b\n")
    _write(fixture / "run_all.py", RUN_ALL)
    folder = make_eval(tmp_path / "evals", grader=GRADER)
    _write(folder / "hidden" / "t1" / "hidden_add.py", OLD_TEST)
    _write(
        folder / "tasks" / "t1.toml",
        'name = "t1"\nprompt = "fix add"\nworkspace = "../../fixture"\noverlay = "../hidden/t1"\n',
    )
    return folder


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def _trials(root: Path, *returned: str) -> list[Path]:
    """A saved trial for each, whose agent made add() return this."""
    left = list(returned)

    def agent(_task: dict[str, Any], ctx: Any) -> str:
        _write(Path(ctx.workspace) / "app.py", f"def add(a, b):\n    return {left.pop(0)}\n")
        return "done"

    made = run_suite(root, config="default", tasks=["t1"], n=len(returned), target=agent)
    return [trial for trial, _ in made.runs]


def _example(trial: Path, expected: str) -> Example:
    run = load_json(trial / "run.json")
    return Example(
        task="t1",
        config_slug=run["config_slug"],
        trial_id=run["trial_id"],
        check="tests",
        expected=expected,
        why="it shows it",
    )


def _propose(root: Path, files: dict[str, str], **changed: Any) -> Proposal:
    overlay = root / "hidden" / "t1"
    sent = [
        HiddenTestFile(
            path=name,
            text=text,
            base_sha256=file_sha256((overlay / name).read_bytes())
            if (overlay / name).is_file()
            else None,
        )
        for name, text in files.items()
    ]
    about = {"task": "t1", "title": "t", "reason": "r", "agent": "codex 1", **changed}
    return proposals.propose_hidden_tests(load_suite(root), files=sent, **about)


def _try(root: Path, proposal: Proposal) -> Proposal:
    suite = load_suite(root)
    proposals.allow_tryout(suite, proposal.id, digest=proposal.revisions[-1].digest)
    try_rest(suite, proposal.id)
    return proposals.read_proposal(suite, proposal.id)


def _accept(root: Path, proposal: Proposal) -> Proposal:
    digest = proposal.revisions[-1].digest
    return proposals.accept(load_suite(root), proposal.id, digest=digest)


def _said_of_nothing_done(proposal: Proposal) -> tuple[str, str]:
    assert proposal.tryout is not None and proposal.tryout.nothing_done is not None
    return proposal.tryout.nothing_done.effect, proposal.tryout.nothing_done.says


def test_a_new_test_is_tried_and_then_accepted(root: Path) -> None:
    right, hardcoded = _trials(root, "a + b", "5")
    examples = [_example(right, "pass"), _example(hardcoded, "fail")]
    proposal = _propose(root, {NEW_FILE: NEW_TEST}, examples=examples)
    with pytest.raises(ProposalConflictError, match="only after they were tried"):
        _accept(root, proposal)

    tried = _try(root, proposal)
    assert _said_of_nothing_done(tried) == ("fails", "")
    answers = {a.trial_id: a.verdict for a in tried.answers_on(tried.revisions[-1])}
    assert answers == {examples[0].trial_id: "pass", examples[1].trial_id: "fail"}
    # Up to here the eval is as it was.
    assert [file["path"] for file in read_hidden_tests(load_suite(root), "t1")] == ["hidden_add.py"]
    assert not (right / "grades").exists()

    assert _accept(root, tried).state == "accepted"
    assert (root / "hidden" / "t1" / NEW_FILE).read_bytes() == NEW_TEST.encode()


def test_a_test_that_passes_when_nothing_was_done_cannot_be_accepted(root: Path) -> None:
    tried = _try(root, _propose(root, {NEW_FILE: EMPTY_TEST}))
    assert _said_of_nothing_done(tried) == ("passes", "")
    with pytest.raises(ProposalConflictError, match="measure nothing"):
        _accept(root, tried)
    assert not (root / "hidden" / "t1" / NEW_FILE).exists()


def test_a_changed_file_that_failed_before_says_nothing_of_the_new_part(root: Path) -> None:
    tried = _try(root, _propose(root, {"hidden_add.py": OLD_TEST + "assert True\n"}))
    effect, says = _said_of_nothing_done(tried)
    assert effect == "not_known"
    assert "'tests' answers fail" in says
    assert _accept(root, tried).state == "accepted"


def test_a_broken_test_shows_the_known_run_it_breaks(root: Path) -> None:
    [right] = _trials(root, "a + b")
    add_known_run(load_suite(root), "fixed", right, verdict="pass", why="read it")
    proposal = _propose(root, {NEW_FILE: BROKEN_TEST})
    latest = proposal.revisions[-1]
    assert latest.hidden_tests is not None and latest.hidden_tests.has_known_good
    assert [effect.effect for effect in latest.known] == ["not_known"]

    tried = _try(root, proposal)
    # A broken test fails a trial in which nothing was done, just as a good one does.
    assert _said_of_nothing_done(tried)[0] == "fails"
    assert [effect.effect for effect in tried.known_on(latest)] == ["breaks"]


def test_a_connected_agent_reads_proposes_and_tries_them(root: Path) -> None:
    async def work(call: Any) -> None:
        held, _ = await call("read_hidden_tests", task="t1")
        [old] = held["files"]
        assert (old["path"], old["text"]) == ("hidden_add.py", OLD_TEST)
        sent = [
            {"path": old["path"], "text": NEW_TEST, "base_sha256": old["sha256"]},
            {"path": NEW_FILE, "text": NEW_TEST},
        ]
        about = {"task": "t1", "files": sent, "title": "t", "reason": "r"}
        shown, _ = await call("propose_hidden_tests", **about)
        assert shown["nothing_done"] == "not tried yet"
        assert set(shown["diffs"]) == {"hidden/t1/hidden_add.py", f"hidden/t1/{NEW_FILE}"}
        assert any("no confirmed known run" in line for line in shown["look_at"])

        suite = load_suite(root)
        proposal = proposals.read_proposal(suite, shown["proposal_id"])
        proposals.allow_tryout(suite, proposal.id, digest=proposal.revisions[-1].digest)
        tried, _ = await call("try_on_examples", proposal_id=proposal.id)
        # Its file failed this trial before the change too.
        assert tried["nothing_done"]["effect"] == "not_known"

    _with_agent(root, work, wait_secs=60)


def test_a_task_without_a_known_good_run_says_so(root: Path) -> None:
    subject = _propose(root, {NEW_FILE: NEW_TEST}).revisions[-1].hidden_tests
    assert subject is not None and not subject.has_known_good


@pytest.mark.parametrize(
    "name",
    ["../t2/hidden.py", "/etc/hidden.py", "a//b.py", "", "C:/x.py", "a\\b.py", "tests/..", "."],
)
def test_a_path_that_leaves_the_overlay_is_refused(root: Path, name: str) -> None:
    file = HiddenTestFile(path=name, text=NEW_TEST)
    with pytest.raises(ProposalRefusedError):
        proposals.propose_hidden_tests(
            load_suite(root), task="t1", files=[file], title="t", reason="r", agent="codex 1"
        )


def test_an_overlay_that_two_tasks_share_or_that_lies_outside_is_refused(root: Path) -> None:
    task = root / "tasks" / "t1.toml"
    text = task.read_text(encoding="utf-8")
    _write(root / "tasks" / "t2.toml", text.replace('"t1"', '"t2"', 1))
    with pytest.raises(ProposalRefusedError, match="share one overlay"):
        _propose(root, {NEW_FILE: NEW_TEST})

    (root / "tasks" / "t2.toml").unlink()
    (root.parent / "elsewhere").mkdir()
    _write(task, text.replace("../hidden/t1", "../../elsewhere"))
    with pytest.raises(ProposalRefusedError, match="outside the eval folder"):
        _propose(root, {NEW_FILE: NEW_TEST})


def test_a_test_that_changed_since_is_not_overwritten(root: Path) -> None:
    tried = _try(root, _propose(root, {"hidden_add.py": NEW_TEST}))
    mine = OLD_TEST + "# the person's\n"
    _write(root / "hidden" / "t1" / "hidden_add.py", mine)
    with pytest.raises(ProposalConflictError, match=r"hidden_add\.py changed"):
        _accept(root, tried)
    assert (root / "hidden" / "t1" / "hidden_add.py").read_text(encoding="utf-8") == mine


def test_a_write_that_fails_leaves_no_file_changed(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tried = _try(root, _propose(root, {NEW_FILE: NEW_TEST, "hidden_add.py": NEW_TEST}))
    write = file_changes.atomic_write_bytes

    def refuses_the_second(path: Path, payload: bytes) -> None:
        if path.name == "hidden_add.py":
            raise OSError("No space left on device")
        write(path, payload)

    with monkeypatch.context() as patched:
        patched.setattr(file_changes, "atomic_write_bytes", refuses_the_second)
        with pytest.raises(OSError, match="No space left"):
            _accept(root, tried)
    held = [(f["path"], f["text"]) for f in read_hidden_tests(load_suite(root), "t1")]
    assert held == [("hidden_add.py", OLD_TEST)]
    assert proposals.read_proposal(load_suite(root), tried.id).state == "open"


def test_a_revision_stays_with_its_task_and_has_to_be_tried_again(root: Path) -> None:
    tried = _try(root, _propose(root, {NEW_FILE: EMPTY_TEST}))
    revised = _propose(root, {NEW_FILE: NEW_TEST}, proposal_id=tried.id)
    with pytest.raises(ProposalConflictError, match="only after they were tried"):
        _accept(root, revised)
    assert _accept(root, _try(root, revised)).state == "accepted"

    other = _propose(root, {NEW_FILE: EMPTY_TEST})
    grader = root / "graders" / "default.toml"
    with pytest.raises(ProposalRefusedError):
        proposals.propose_change(
            load_suite(root),
            grader="default",
            base_sha256=file_sha256(grader.read_bytes()),
            new_text=GRADER + "# more\n",
            title="t",
            reason="r",
            agent="codex 1",
            proposal_id=other.id,
        )
