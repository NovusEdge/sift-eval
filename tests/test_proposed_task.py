"""Proposals that add a task to an eval."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest
from small_eval import make_eval
from test_mcp_server import _with_agent
from test_proposal_routes import _get
from test_serve import _running_server

from sift_eval import file_changes, proposals
from sift_eval.check_tryout import try_rest
from sift_eval.grader import grade_suite
from sift_eval.hidden_tests import HiddenTestFile
from sift_eval.known_runs import grade_known_runs, load_known_runs
from sift_eval.proposals import Proposal, ProposalConflictError, ProposalRefusedError
from sift_eval.regrading import saved_grades
from sift_eval.runner import run_suite
from sift_eval.store import load_suite

PYTHON = Path(sys.executable).as_posix()
GRADER = f"""name = "default"

[[checks]]
name = "tests"
type = "command"
cmd = "{PYTHON} hidden_mul.py"
"""
TEST = "import app\n\nassert app.mul(2, 3) == 6\n"
EMPTY_TEST = "assert True\n"


def _diff(body: str) -> str:
    return (
        "diff --git a/app.py b/app.py\n--- a/app.py\n+++ b/app.py\n@@ -1,2 +1,2 @@\n"
        f" def mul(a, b):\n-    return 0\n+    return {body}\n"
    )


@pytest.fixture
def root(tmp_path: Path) -> Path:
    fixture = tmp_path / "fixture"
    fixture.mkdir()
    _write(fixture / "app.py", "def mul(a, b):\n    return 0\n")
    folder = make_eval(tmp_path / "evals", grader=GRADER)
    _write(
        folder / "tasks" / "t1.toml",
        'name = "t1"\nprompt = "p"\nworkspace = "../../fixture"\n',
    )
    return folder


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def _propose(root: Path, **changed: Any) -> Proposal:
    about = {
        "name": "mul",
        "prompt": "Make mul() multiply.\nKeep its name.",
        "workspace": "../../fixture",
        "patch": _diff("a * b"),
        "files": [HiddenTestFile(path="hidden_mul.py", text=TEST)],
        "title": "t",
        "reason": "r",
        "agent": "codex 1",
        **changed,
    }
    return proposals.propose_task(load_suite(root), **about)


def _try(root: Path, proposal: Proposal) -> Proposal:
    suite = load_suite(root)
    proposals.allow_tryout(suite, proposal.id, digest=proposal.revisions[-1].digest)
    try_rest(suite, proposal.id)
    return proposals.read_proposal(suite, proposal.id)


def _accept(root: Path, proposal: Proposal, **changed: Any) -> Proposal:
    digest = proposal.revisions[-1].digest
    return proposals.accept(load_suite(root), proposal.id, digest=digest, **changed)


def _said(proposal: Proposal) -> tuple[str, str]:
    tryout = proposal.tryout
    assert tryout is not None and tryout.nothing_done and tryout.reference
    return tryout.nothing_done.effect, tryout.reference.effect


def test_a_tried_task_is_accepted_and_its_patch_kept_as_a_known_run(root: Path) -> None:
    run_suite(root, config="default", tasks=["t1"], n=1, target=lambda _t, _c: "")
    grade_suite(load_suite(root))
    proposal = _propose(root)
    with pytest.raises(ProposalConflictError, match="only after it was tried"):
        _accept(root, proposal)

    tried = _try(root, proposal)
    assert _said(tried) == ("fails", "passes")
    # Trying adds no task and no trial.
    assert list(load_suite(root).tasks) == ["t1"]

    accepted = _accept(root, tried, keep=True)
    assert accepted.state == "accepted"
    suite = load_suite(root)
    assert suite.tasks["mul"].prompt == "Make mul() multiply.\nKeep its name."
    assert (root / "hidden" / "mul" / "hidden_mul.py").read_text(encoding="utf-8") == TEST
    assert accepted.kept_examples is not None
    assert accepted.kept_examples.kept == ["mul/reference"]
    [known] = load_known_runs(suite)
    assert (known.verdict, known.suggested) == ("pass", False)
    [row] = grade_known_runs(suite, config="default", grader="default")
    assert (row["verdict"], row["wrong"]) == ("pass", [])
    # The grade of the other task's trial still counts.
    assert [saved.is_current for saved in saved_grades(suite, suite.graders["default"])] == [True]


def test_the_proposal_list_shows_what_a_tried_task_said(root: Path) -> None:
    _try(root, _propose(root))
    with _running_server(root) as addr:
        [entry] = _get(addr, "/api/evals/orders/proposals")[1]["proposals"]
    assert (entry["nothing_done"], entry["reference"]) == ("fails", "passes")
    assert entry["stages"] == ["tasks"]


@pytest.mark.parametrize(
    ("changed", "said", "why"),
    [
        (
            {"files": [HiddenTestFile(path="hidden_mul.py", text=EMPTY_TEST)]},
            ("passes", "passes"),
            "measures nothing",
        ),
        ({"patch": _diff("a + b")}, ("fails", "fails"), "reference patch does not pass"),
        ({"patch": "not a diff"}, ("fails", "not_known"), "not known whether the reference"),
    ],
)
def test_a_task_whose_try_does_not_show_both_cannot_be_accepted(
    root: Path, changed: dict[str, Any], said: tuple[str, str], why: str
) -> None:
    tried = _try(root, _propose(root, **changed))
    assert _said(tried) == said
    with pytest.raises(ProposalConflictError, match=why):
        _accept(root, tried)
    assert not (root / "tasks" / "mul.toml").exists()


@pytest.mark.parametrize(
    ("changed", "why"),
    [
        ({"name": "t1"}, "has a task"),
        ({"name": "T1"}, "has a task"),
        ({"name": "../x"}, "Invalid task name"),
        ({"workspace": "../.."}, "No task of the eval uses the workspace"),
        ({"workspace": "../../fixture@--output=x"}, "not in the repository|not a git ref"),
        ({"files": [HiddenTestFile(path="../t1/x.py", text=TEST)]}, "not the path|leads out"),
    ],
)
def test_a_task_that_is_taken_or_reaches_outside_is_refused(
    root: Path, changed: dict[str, Any], why: str
) -> None:
    with pytest.raises(ProposalRefusedError, match=why):
        _propose(root, **changed)


def test_a_name_that_was_taken_since_is_not_overwritten(root: Path) -> None:
    tried = _try(root, _propose(root))
    mine = 'name = "mul"\nprompt = "mine"\n'
    _write(root / "tasks" / "mul.toml", mine)
    with pytest.raises(ProposalConflictError, match=r"mul\.toml changed"):
        _accept(root, tried)
    assert (root / "tasks" / "mul.toml").read_text(encoding="utf-8") == mine


def test_an_interrupted_accept_leaves_no_task(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    tried = _try(root, _propose(root))
    write = file_changes.atomic_write_bytes

    def refuses_the_task(path: Path, payload: bytes) -> None:
        if path.name == "mul.toml":
            raise OSError("No space left on device")
        write(path, payload)

    with monkeypatch.context() as patched:
        patched.setattr(file_changes, "atomic_write_bytes", refuses_the_task)
        with pytest.raises(OSError, match="No space left"):
            _accept(root, tried)
    assert not (root / "hidden" / "mul" / "hidden_mul.py").exists()
    assert not (root / "tasks" / "mul.toml").exists()
    # The empty folder that is left does not keep it from being accepted.
    assert _accept(root, tried).state == "accepted"


def test_a_connected_agent_proposes_and_tries_a_task(root: Path) -> None:
    async def work(call: Any) -> None:
        shown, _ = await call(
            "propose_task",
            name="mul",
            prompt="multiply",
            workspace="../../fixture",
            reference_patch=_diff("a * b"),
            files=[{"path": "hidden_mul.py", "text": TEST}],
            title="t",
            reason="r",
        )
        assert shown["nothing_done"] == shown["reference_patch"] == "not tried yet"
        assert set(shown["diffs"]) == {"tasks/mul.toml", "hidden/mul/hidden_mul.py"}

        suite = load_suite(root)
        proposal = proposals.read_proposal(suite, shown["proposal_id"])
        proposals.allow_tryout(suite, proposal.id, digest=proposal.revisions[-1].digest)
        tried, _ = await call("try_on_examples", proposal_id=proposal.id)
        while tried["remaining"]:
            tried, _ = await call("try_on_examples", proposal_id=proposal.id)
        assert tried["nothing_done"]["effect"] == "fails"
        assert tried["reference_patch"]["effect"] == "passes"

    _with_agent(root, work, wait_secs=60)
