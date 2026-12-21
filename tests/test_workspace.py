import shutil
import subprocess
from pathlib import Path

import pytest

from sift_eval.workspace import (
    MaterializeError,
    capture_diff,
    materialize_for_grading,
    provision_workspace,
)


def _make_fixture_repo(root: Path) -> Path:
    root.mkdir(parents=True)
    (root / "app.py").write_text("def add(a, b):\n    return a - b\n")
    (root / "node_modules" / "pkg").mkdir(parents=True)
    (root / "node_modules" / "pkg" / "index.js").write_text("module.exports = 42;\n")
    # Also initialize a git repo with history to prove clean_git strips history
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(["git", "config", "user.name", "T"], cwd=root, check=True)
    subprocess.run(["git", "config", "user.email", "t@e"], cwd=root, check=True)
    subprocess.run(["git", "add", "app.py"], cwd=root, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "secret historical commit"], cwd=root, check=True)
    return root


def test_clean_git_strips_history_keeps_deps_and_captures_untracked_diff(tmp_path: Path):
    fixture = _make_fixture_repo(tmp_path / "fixture")
    ws = provision_workspace(str(fixture), ignore_globs=("node_modules", ".venv"))
    try:
        # Prior git history is stripped (single baseline commit)
        log = subprocess.check_output(["git", "log", "--oneline"], cwd=ws.path, text=True)
        assert len(log.strip().splitlines()) == 1
        assert "secret historical commit" not in log

        # Ignored fixture dependency directory is still present on disk
        assert (ws.path / "node_modules" / "pkg" / "index.js").read_text() == "module.exports = 42;\n"

        # Agent edits tracked file, adds new file, and touches ignored dir
        (ws.path / "app.py").write_text("def add(a, b):\n    return a + b\n")
        (ws.path / "new_helper.py").write_text("X = 1\n")
        (ws.path / "node_modules" / "pkg" / "extra.js").write_text("ignored\n")

        diff = capture_diff(ws.path, max_diff_bytes=1024 * 1024)
        assert diff.has_diff is True
        assert diff.truncated is False
        assert diff.changed_files == {
            "added": ["new_helper.py"],
            "modified": ["app.py"],
            "deleted": [],
        }
        assert b"new_helper.py" in diff.patch_bytes
        assert b"extra.js" not in diff.patch_bytes
    finally:
        shutil.rmtree(ws.path, ignore_errors=True)


def test_materialize_verifies_baseline_applies_diff_and_overlay(tmp_path: Path):
    fixture = _make_fixture_repo(tmp_path / "fixture")
    overlay = tmp_path / "overlay"
    overlay.mkdir()
    (overlay / "test_hidden.py").write_text("from app import add\nassert add(2, 3) == 5\n")

    ws = provision_workspace(str(fixture), ignore_globs=("node_modules",))
    try:
        (ws.path / "app.py").write_text("def add(a, b):\n    return a + b\n")
        diff = capture_diff(ws.path, max_diff_bytes=1024 * 1024)
    finally:
        shutil.rmtree(ws.path, ignore_errors=True)

    patch_path = tmp_path / "diff.patch"
    patch_path.write_bytes(diff.patch_bytes)

    mat = materialize_for_grading(
        str(fixture),
        ws.baseline_tree_sha,
        ("node_modules",),
        patch_path,
        overlay_dir=overlay,
    )
    try:
        assert (mat / "app.py").read_text() == "def add(a, b):\n    return a + b\n"
        assert (mat / "node_modules" / "pkg" / "index.js").is_file()
        assert (mat / "test_hidden.py").is_file()
    finally:
        shutil.rmtree(mat, ignore_errors=True)

    # Mutating fixture breaks baseline_tree_sha verification loudly
    (fixture / "app.py").write_text("def add(a, b):\n    return 0\n")
    with pytest.raises(MaterializeError, match="baseline tree mismatch"):
        materialize_for_grading(
            str(fixture),
            ws.baseline_tree_sha,
            ("node_modules",),
            patch_path,
        )


def test_capture_diff_truncation_flag(tmp_path: Path):
    fixture = _make_fixture_repo(tmp_path / "fixture")
    ws = provision_workspace(str(fixture), ignore_globs=("node_modules",))
    try:
        (ws.path / "big.txt").write_text("A" * 5000)
        diff = capture_diff(ws.path, max_diff_bytes=100)
        assert diff.truncated is True
        assert len(diff.patch_bytes) == 100
    finally:
        shutil.rmtree(ws.path, ignore_errors=True)
