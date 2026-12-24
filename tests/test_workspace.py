import shutil
import subprocess
from pathlib import Path

import pytest

from sift_eval.patch import patch_files
from sift_eval.workspace import (
    MaterializeError,
    WorkspaceError,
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


def test_provision_strips_history_keeps_deps(tmp_path: Path):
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

        diff = capture_diff(ws, max_diff_bytes=1024 * 1024)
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


def test_materialize_baseline_diff_and_overlay(tmp_path: Path):
    fixture = _make_fixture_repo(tmp_path / "fixture")
    overlay = tmp_path / "overlay"
    overlay.mkdir()
    (overlay / "test_hidden.py").write_text("from app import add\nassert add(2, 3) == 5\n")

    ws = provision_workspace(str(fixture), ignore_globs=("node_modules",))
    try:
        (ws.path / "app.py").write_text("def add(a, b):\n    return a + b\n")
        diff = capture_diff(ws, max_diff_bytes=1024 * 1024)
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
        diff = capture_diff(ws, max_diff_bytes=100)
        assert diff.truncated is True
        assert len(diff.patch_bytes) == 100
    finally:
        shutil.rmtree(ws.path, ignore_errors=True)


def test_provision_bypasses_gpgsign_and_hooks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    fixture = _make_fixture_repo(tmp_path / "fixture")
    hooks_dir = tmp_path / "hooks"
    hooks_dir.mkdir()
    pre_commit = hooks_dir / "pre-commit"
    pre_commit.write_text("#!/bin/sh\necho 'hook blocked' >&2\nexit 1\n")
    pre_commit.chmod(0o755)

    gitconfig = tmp_path / "gitconfig"
    gitconfig.write_text(
        f"[commit]\n\tgpgsign = true\n[gpg]\n\tprogram = /nonexistent-gpg-bin\n[core]\n\thooksPath = {hooks_dir}\n"
    )
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(gitconfig))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")

    ws = provision_workspace(str(fixture), ignore_globs=("node_modules",))
    try:
        assert len(ws.baseline_tree_sha) == 40
        assert len(ws.baseline_commit_sha) == 40
    finally:
        shutil.rmtree(ws.path, ignore_errors=True)


def test_diff_includes_agent_commits(tmp_path: Path):
    fixture = tmp_path / "fixture"
    fixture.mkdir()
    (fixture / "a.txt").write_text("original\n")

    ws = provision_workspace(str(fixture), ignore_globs=())
    try:
        # Agent edits a.txt, adds b.txt, and commits both
        (ws.path / "a.txt").write_text("updated\n")
        (ws.path / "b.txt").write_text("brand new\n")
        subprocess.run(["git", "add", "b.txt"], cwd=ws.path, check=True)
        subprocess.run(["git", "commit", "-qam", "agent fix"], cwd=ws.path, check=True)

        diff = capture_diff(ws, max_diff_bytes=1024 * 1024)
        assert diff.has_diff is True
        assert diff.truncated is False
        assert diff.changed_files == {
            "added": ["b.txt"],
            "modified": ["a.txt"],
            "deleted": [],
        }
        assert b"updated" in diff.patch_bytes
        assert b"brand new" in diff.patch_bytes
    finally:
        shutil.rmtree(ws.path, ignore_errors=True)

    patch_path = tmp_path / "diff.patch"
    patch_path.write_bytes(diff.patch_bytes)
    mat = materialize_for_grading(str(fixture), ws.baseline_tree_sha, (), patch_path)
    try:
        assert (mat / "a.txt").read_text() == "updated\n"
        assert (mat / "b.txt").read_text() == "brand new\n"
    finally:
        shutil.rmtree(mat, ignore_errors=True)


def test_fixture_dir_with_at_sign(tmp_path: Path):
    fixture = tmp_path / "tool@v2"
    fixture.mkdir()
    (fixture / "main.py").write_text("print('ok')\n")

    ws = provision_workspace(str(fixture), ignore_globs=())
    try:
        assert (ws.path / "main.py").read_text() == "print('ok')\n"
    finally:
        shutil.rmtree(ws.path, ignore_errors=True)


def test_global_gitignore_has_no_effect(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    fixture = tmp_path / "fixture"
    fixture.mkdir()
    (fixture / "keep.txt").write_text("keep\n")
    (fixture / "base.secret").write_text("base secret\n")

    global_ignore = tmp_path / "global_ignore"
    global_ignore.write_text("*.secret\n")
    gitconfig = tmp_path / "gitconfig"
    gitconfig.write_text(f"[core]\n\texcludesFile = {global_ignore}\n")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(gitconfig))

    ws = provision_workspace(str(fixture), ignore_globs=())
    try:
        tracked = subprocess.check_output(["git", "ls-files"], cwd=ws.path, text=True).splitlines()
        assert "base.secret" in tracked

        (ws.path / "foo.secret").write_text("agent secret\n")
        diff = capture_diff(ws, max_diff_bytes=1024 * 1024)
        assert diff.changed_files["added"] == ["foo.secret"]
        assert b"foo.secret" in diff.patch_bytes
    finally:
        shutil.rmtree(ws.path, ignore_errors=True)


def _git_config(workspace: Path, key: str, value: str) -> None:
    subprocess.run(["git", "config", key, value], cwd=workspace, check=True)


def _send_py_files_through(workspace: Path, attribute: str, setting: str, tool: Path) -> None:
    (workspace / ".git" / "info" / "attributes").write_text(f"*.py {attribute}=x\n")
    _git_config(workspace, setting, str(tool))


def _install_hook(workspace: Path, tool: Path) -> None:
    hooks = workspace / ".git" / "hooks"
    hooks.mkdir(exist_ok=True)
    shutil.copy(tool, hooks / "post-index-change")


def _name_another_common_dir(workspace: Path, tool: Path) -> None:
    """A copy of .git whose config runs the tool, named by a `commondir` file."""
    common = tool.parent / "common"
    shutil.copytree(workspace / ".git", common)
    _git_config(common, "core.fsmonitor", str(tool))
    (workspace / ".git" / "commondir").write_text(f"{common}\n")


def _commit(folder: Path) -> None:
    identity = ["-c", "user.name=agent", "-c", "user.email=agent@example.invalid"]
    subprocess.run(["git", "add", "-A"], cwd=folder, check=True)
    subprocess.run(
        ["git", *identity, "commit", "-q", "--no-gpg-sign", "--allow-empty", "-m", "agent"],
        cwd=folder,
        check=True,
    )


def _make_a_repository_in_a_subfolder(workspace: Path, tool: Path) -> None:
    nested = workspace / "nested"
    nested.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=nested, check=True)
    _commit(nested)
    _git_config(nested, "core.fsmonitor", str(tool))


def _replace_the_baseline_commit(workspace: Path, tool: Path) -> None:
    """Commit the agent's files, then have git read that commit wherever it meets the baseline."""
    baseline = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=workspace, text=True)
    _commit(workspace)
    subprocess.run(["git", "replace", baseline.strip(), "HEAD"], cwd=workspace, check=True)


# What an agent can leave behind. The settings that name `tool` have git run it; the rest
# make the saved patch unreadable, empty or about another folder.
_LEFT_IN_GIT = {
    "another common dir": _name_another_common_dir,
    "nested repository": _make_a_repository_in_a_subfolder,
    "replaced baseline": _replace_the_baseline_commit,
    "external diff": lambda ws, tool: _git_config(ws, "diff.external", str(tool)),
    "file watcher": lambda ws, tool: _git_config(ws, "core.fsmonitor", str(tool)),
    "textconv": lambda ws, tool: _send_py_files_through(ws, "diff", "diff.x.textconv", tool),
    "clean filter": lambda ws, tool: _send_py_files_through(ws, "filter", "filter.x.clean", tool),
    "hook": _install_hook,
    "colour": lambda ws, tool: _git_config(ws, "color.ui", "always"),
    "no prefix": lambda ws, tool: _git_config(ws, "diff.noprefix", "true"),
    # The tool's folder stands for any folder of the user's that is not the workspace.
    "another work tree": lambda ws, tool: _git_config(ws, "core.worktree", str(tool.parent)),
}


@pytest.fixture
def agent_workspace(tmp_path: Path):
    """A workspace an agent changed two files in, and a tool that records being run."""
    fixture = tmp_path / "fixture"
    # In a folder named like the prefix git puts before a path, so that a patch written
    # without prefixes would be read as naming `a.py`.
    (fixture / "b").mkdir(parents=True)
    (fixture / "b" / "a.py").write_text("one\n")
    was_run = tmp_path / "tool" / "was-run"
    tool = tmp_path / "tool" / "tool.sh"
    tool.parent.mkdir()
    tool.write_text(f"#!/bin/sh\necho ran >> {was_run}\ncat 2>/dev/null\nexit 0\n")
    tool.chmod(0o755)
    ws = provision_workspace(str(fixture), ignore_globs=())
    (ws.path / "b" / "a.py").write_text("two\n")
    (ws.path / "new.py").write_text("new\n")
    yield ws, tool, was_run
    shutil.rmtree(ws.path, ignore_errors=True)


@pytest.mark.parametrize("left_in_git", _LEFT_IN_GIT)
def test_capture_diff_obeys_nothing_the_agent_left_in_git(agent_workspace, left_in_git: str):
    ws, tool, was_run = agent_workspace
    _LEFT_IN_GIT[left_in_git](ws.path, tool)

    captured = capture_diff(ws, max_diff_bytes=1 << 20)

    assert not was_run.exists()
    assert captured.changed_files["modified"] == ["b/a.py"]
    assert "new.py" in captured.changed_files["added"]
    found = patch_files(captured.patch_bytes.decode("utf-8", "replace"))
    lines_changed = {file.path: (file.added, file.removed) for file in found}
    assert lines_changed["b/a.py"] == (1, 1)
    assert lines_changed["new.py"] == (1, 0)


def test_capture_diff_does_not_write_through_a_config_made_into_a_link(agent_workspace):
    ws, tool, _ = agent_workspace
    users_file = tool.parent / "users-file.txt"
    users_file.write_text("the user's own file\n")
    (ws.path / ".git" / "config").unlink()
    (ws.path / ".git" / "config").symlink_to(users_file)

    capture_diff(ws, max_diff_bytes=1 << 20)

    assert users_file.read_text() == "the user's own file\n"


def test_materialize_rejects_overlay_symlinks(tmp_path: Path):
    fixture = _make_fixture_repo(tmp_path / "fixture")
    outside = tmp_path / "outside"
    outside.mkdir()

    # Case 1: Agent patch places a symlink directly at an overlay file path
    overlay_file = tmp_path / "overlay_file"
    overlay_file.mkdir()
    (overlay_file / "test_hidden.py").write_text("assert True\n")

    victim_file = outside / "pwned.txt"
    ws1 = provision_workspace(str(fixture), ignore_globs=("node_modules",))
    try:
        (ws1.path / "test_hidden.py").symlink_to(victim_file)
        diff1 = capture_diff(ws1, max_diff_bytes=1024 * 1024)
    finally:
        shutil.rmtree(ws1.path, ignore_errors=True)

    patch1 = tmp_path / "symlink_file.patch"
    patch1.write_bytes(diff1.patch_bytes)

    with pytest.raises(MaterializeError, match="overlay target traverses symlink"):
        materialize_for_grading(
            str(fixture),
            ws1.baseline_tree_sha,
            ("node_modules",),
            patch1,
            overlay_dir=overlay_file,
        )
    assert not victim_file.exists()

    # Case 2: Agent patch places a symlink at a parent directory of an overlay file
    overlay_dir = tmp_path / "overlay_dir"
    (overlay_dir / "hidden_dir").mkdir(parents=True)
    (overlay_dir / "hidden_dir" / "test_hidden.py").write_text("assert True\n")

    ws2 = provision_workspace(str(fixture), ignore_globs=("node_modules",))
    try:
        (ws2.path / "hidden_dir").symlink_to(outside)
        diff2 = capture_diff(ws2, max_diff_bytes=1024 * 1024)
    finally:
        shutil.rmtree(ws2.path, ignore_errors=True)

    patch2 = tmp_path / "symlink_dir.patch"
    patch2.write_bytes(diff2.patch_bytes)

    with pytest.raises(MaterializeError, match="overlay target traverses symlink"):
        materialize_for_grading(
            str(fixture),
            ws2.baseline_tree_sha,
            ("node_modules",),
            patch2,
            overlay_dir=overlay_dir,
        )
    assert not (outside / "test_hidden.py").exists()


def test_provision_oserror_cleans_temp_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    import sift_eval.workspace as ws_mod

    fixture = tmp_path / "fixture"
    fixture.mkdir()
    (fixture / "a.txt").write_text("hi\n")

    created_dirs: list[Path] = []

    def _boom_copy(_src: Path, dst: Path) -> None:
        created_dirs.append(dst)
        raise OSError("No space left on device")

    monkeypatch.setattr(ws_mod, "_copy_dir_cow", _boom_copy)

    with pytest.raises(WorkspaceError, match="No space left on device"):
        provision_workspace(str(fixture), ignore_globs=())

    assert len(created_dirs) == 1
    assert not created_dirs[0].exists()

