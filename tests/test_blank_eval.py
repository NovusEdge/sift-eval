"""An eval that starts with no task, on a repository its eval.toml names."""

from __future__ import annotations

import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
from test_proposed_task import TEST, _diff

from sift_eval import proposals
from sift_eval.check_tryout import try_rest
from sift_eval.eval_folders import eval_definition
from sift_eval.hidden_tests import HiddenTestFile
from sift_eval.proposals import ProposalRefusedError
from sift_eval.store import load_suite

PYTHON = Path(sys.executable).as_posix()
GRADER = f'name = "default"\n\n[[checks]]\nname = "tests"\ntype = "command"\ncmd = "{PYTHON} hidden_mul.py"\n'


def git(folder: Path, *args: str) -> None:
    identity = ["-c", "user.name=t", "-c", "user.email=t@t"]
    subprocess.run(["git", *identity, *args], cwd=folder, check=True, capture_output=True)


def make_repo(folder: Path) -> Path:
    folder.mkdir(parents=True)
    (folder / "app.py").write_text(
        "def mul(a, b):\n    return 0\n", encoding="utf-8", newline="\n"
    )
    git(folder, "init", "-q")
    git(folder, "add", "app.py")
    git(folder, "commit", "-q", "-m", "base")
    return folder


def make_blank(root: Path, workspace: str) -> Path:
    for part in ("tasks", "configs", "graders"):
        (root / part).mkdir(parents=True)
    (root / "eval.toml").write_text(
        f'name = "blank"\nworkspace = "{workspace}"\n', encoding="utf-8"
    )
    (root / "configs" / "default.toml").write_text('name = "default"\n', encoding="utf-8")
    (root / "graders" / "default.toml").write_text(GRADER, encoding="utf-8", newline="\n")
    return root


def propose_mul(root: Path, workspace: str) -> proposals.Proposal:
    return proposals.propose_task(
        load_suite(root),
        name="mul",
        prompt="Make mul() multiply.",
        workspace=workspace,
        patch=_diff("a * b"),
        files=[HiddenTestFile(path="hidden_mul.py", text=TEST)],
        title="t",
        reason="r",
        agent="codex",
    )


@pytest.mark.parametrize("ref", ["", "@HEAD"])
def test_propose_task_takes_the_evals_workspace_with_and_without_ref(
    tmp_path: Path, ref: str
) -> None:
    make_repo(tmp_path / "repo")
    root = make_blank(tmp_path / "blank", f"../repo{ref}")
    assert load_suite(root).tasks == {}
    for written in ("../../repo", "../../repo@HEAD"):
        proposal = propose_mul(root, written)
        assert proposal.revisions[-1].new_task is not None


def test_a_first_task_on_the_declared_workspace_is_accepted(tmp_path: Path) -> None:
    make_repo(tmp_path / "repo")
    root = make_blank(tmp_path / "blank", "../repo@HEAD")
    proposal = propose_mul(root, "../../repo@HEAD")
    suite = load_suite(root)
    proposals.allow_tryout(suite, proposal.id, digest=proposal.revisions[-1].digest)
    try_rest(suite, proposal.id)
    tried = proposals.read_proposal(suite, proposal.id)
    accepted = proposals.accept(load_suite(root), proposal.id, digest=tried.revisions[-1].digest)
    assert accepted.state == "accepted"
    assert list(load_suite(root).tasks) == ["mul"]


def test_a_workspace_neither_the_eval_nor_a_task_names_is_refused(tmp_path: Path) -> None:
    make_repo(tmp_path / "repo")
    make_repo(tmp_path / "other")
    root = make_blank(tmp_path / "blank", "../repo")
    with pytest.raises(ProposalRefusedError, match=r"\.\./\.\./repo$"):
        propose_mul(root, "../../other")


def test_read_eval_shows_a_workspace_that_propose_task_takes(tmp_path: Path) -> None:
    # The agent copies what read_eval shows, which is the resolved path with its ref.
    make_repo(tmp_path / "repo")
    root = make_blank(tmp_path / "blank", "../repo@HEAD")
    shown = eval_definition(load_suite(root))["workspace"]
    task_file = propose_mul(root, shown).revisions[-1].files[0].new_text
    assert tomllib.loads(task_file)["workspace"] == "../../repo@HEAD"
