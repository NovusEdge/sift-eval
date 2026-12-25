"""scripts/land.sh against real repositories, with stand-ins for GitHub and docket."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

LAND = Path(__file__).parent.parent / "scripts" / "land.sh"

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="a bash script for developers")

# Merges the branch into the bare origin as GitHub would: with no custom merge driver.
FAKE_GH = """#!/usr/bin/env bash
state=$FAKE_GITHUB
case "$1 $2" in
  "pr list") [ -e "$state/open" ] && echo 7; exit 0 ;;
  "pr create") touch "$state/open" ;;
  "pr checks") cat "$state/failed" 2>/dev/null; exit 0 ;;
  "pr merge")
    [ -e "$state/failed" ] && exit 0
    git clone -q "$state/origin.git" "$state/clone" && cd "$state/clone" &&
      git checkout -q main && git merge -q origin/topic && git push -q origin main &&
      touch "$state/merged" ;;
  "pr view")
    if [ "$5" = number ] || [ "$4" = number ]; then echo 7
    elif [ -e "$state/merged" ]; then echo "MERGED UNKNOWN false"
    else echo "OPEN MERGEABLE false"; fi ;;
esac
"""

# Keeps both sides' records: `docket merge-driver BASE OURS THEIRS`.
FAKE_DOCKET = """#!/usr/bin/env bash
[ "$1" = merge-driver ] && sort -u "$3" "$4" > "$3.new" && mv "$3.new" "$3"
"""


def _git(cwd, *args):
    done = subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True, encoding="utf-8"
    )
    return done.stdout


def _commit(repo, name, text):
    path = repo / name
    path.parent.mkdir(exist_ok=True)
    path.write_text(text, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", f"change {name}")


@pytest.fixture
def work(tmp_path, monkeypatch):
    """A clone on branch `topic`, whose origin's main can be moved with _move_main."""
    tools = tmp_path / "bin"
    tools.mkdir()
    for name, text in (("gh", FAKE_GH), ("docket", FAKE_DOCKET)):
        (tools / name).write_text(text, encoding="utf-8")
        (tools / name).chmod(0o755)
    monkeypatch.setenv("PATH", f"{tools}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_GITHUB", str(tmp_path))
    monkeypatch.setenv("LAND_POLL_SECS", "0")
    monkeypatch.setenv("LAND_LIMIT_SECS", "20")

    _git(tmp_path, "init", "-q", "--bare", "-b", "main", "origin.git")
    _git(tmp_path, "clone", "-q", "origin.git", "work")
    repo = tmp_path / "work"
    _git(repo, "checkout", "-q", "-B", "main")
    _commit(repo, ".gitattributes", ".docket/ledger.jsonl merge=docket\n")
    _commit(repo, ".docket/ledger.jsonl", "a\n")
    _commit(repo, "code.py", "one\n")
    _git(repo, "push", "-q", "origin", "main")
    _git(repo, "checkout", "-q", "-b", "topic")
    return repo


def _move_main(repo, name, text):
    _git(repo, "checkout", "-q", "main")
    _commit(repo, name, text)
    _git(repo, "push", "-q", "origin", "main")
    _git(repo, "checkout", "-q", "topic")


def _land(repo):
    return subprocess.run(
        ["bash", str(LAND)], cwd=repo, capture_output=True, text=True, encoding="utf-8", timeout=60
    )


def test_a_ledger_conflict_is_resolved_and_the_branch_lands(work, tmp_path):
    _commit(work, ".docket/ledger.jsonl", "a\nmine\n")
    _move_main(work, ".docket/ledger.jsonl", "a\ntheirs\n")
    done = _land(work)
    assert done.returncode == 0, done.stderr
    landed = _git(tmp_path / "origin.git", "show", "main:.docket/ledger.jsonl")
    assert landed.split() == ["a", "mine", "theirs"]


def test_main_is_not_merged_in_when_github_can_merge_the_branch(work, tmp_path):
    _commit(work, "new.py", "mine\n")
    tip = _git(work, "rev-parse", "HEAD")
    _move_main(work, "code.py", "two\n")
    done = _land(work)
    assert done.returncode == 0, done.stderr
    assert _git(tmp_path / "origin.git", "rev-parse", "topic") == tip


def test_a_code_conflict_stops_before_the_push_and_names_the_file(work, tmp_path):
    _commit(work, "code.py", "mine\n")
    _move_main(work, "code.py", "theirs\n")
    done = _land(work)
    assert done.returncode == 1
    assert "code.py" in done.stderr
    assert not _git(tmp_path / "origin.git", "branch", "--list", "topic")


def test_a_failed_required_check_stops_the_wait(work, tmp_path):
    _commit(work, "new.py", "mine\n")
    (tmp_path / "failed").write_text("lint\n", encoding="utf-8")
    done = _land(work)
    assert done.returncode == 1
    assert "lint" in done.stderr
