import os
import shutil
import subprocess
import sys
from contextlib import nullcontext
from pathlib import Path

import pytest

from sift_eval import workspace as workspace_module
from sift_eval.cross_os import remove_folder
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
        ws.remove()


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
        ws.remove()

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
        ws.remove()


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
    ws.remove()


def test_fixture_dir_with_at_sign(tmp_path: Path):
    fixture = tmp_path / "tool@v2"
    fixture.mkdir()
    (fixture / "main.py").write_text("print('ok')\n")

    ws = provision_workspace(str(fixture), ignore_globs=())
    try:
        assert (ws.path / "main.py").read_text() == "print('ok')\n"
    finally:
        ws.remove()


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
    gitconfig.write_text(f"[core]\n\texcludesFile = {global_ignore.as_posix()}\n")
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
        ws.remove()


def _git_as_agent(folder: Path, *args: str) -> None:
    identity = ["-c", "user.name=agent", "-c", "user.email=agent@example.invalid"]
    subprocess.run(["git", *identity, *args], cwd=folder, check=True)


def _make_repository(folder: Path) -> None:
    folder.mkdir()
    _git_as_agent(folder, "init", "-q")
    _git_as_agent(folder, "commit", "-q", "--no-gpg-sign", "--allow-empty", "-m", "nested")


def _set_a_file_watcher(repository: Path, outside: Path) -> None:
    """Have git run the tool whenever it looks at this repository's files."""
    _git_as_agent(repository, "config", "core.fsmonitor", str(outside / "tool.sh"))


def _replace_the_baseline_commit(workspace: Path, outside: Path) -> None:
    """Commit the agent's files, then have git read that commit wherever it meets the baseline."""
    baseline = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=workspace, text=True)
    _git_as_agent(workspace, "add", "-A")
    _git_as_agent(workspace, "commit", "-q", "--no-gpg-sign", "-m", "agent")
    _git_as_agent(workspace, "replace", baseline.strip(), "HEAD")


def _link_the_index_outside(workspace: Path, outside: Path) -> None:
    (workspace / ".git" / "index").unlink()
    (workspace / ".git" / "index").symlink_to(outside / "written-by-sift")


def _make_a_nested_repository_with_a_file_watcher(workspace: Path, outside: Path) -> None:
    _make_repository(workspace / "nested")
    _set_a_file_watcher(workspace / "nested", outside)


def _commit_the_work(workspace: Path, outside: Path) -> None:
    _git_as_agent(workspace, "add", "-A")
    _git_as_agent(workspace, "commit", "-q", "--no-gpg-sign", "-m", "agent")


_LEFT_BY_THE_AGENT = {
    "committed work": _commit_the_work,
    "file watcher": _set_a_file_watcher,
    "replaced baseline": _replace_the_baseline_commit,
    "index linked outside": _link_the_index_outside,
    "nested repository": _make_a_nested_repository_with_a_file_watcher,
    "no .git": lambda workspace, outside: remove_folder(workspace / ".git"),
}


@pytest.fixture
def outside(tmp_path: Path) -> Path:
    """A folder the agent's sandbox does not reach, with a tool that leaves a file when run."""
    folder = tmp_path / "outside"
    folder.mkdir()
    tool = folder / "tool.sh"
    tool.write_text(f"#!/bin/sh\necho ran >> {folder / 'was-run'}\n")
    tool.chmod(0o755)
    return folder


@pytest.mark.parametrize("left_by_the_agent", _LEFT_BY_THE_AGENT)
def test_the_diff_is_read_without_the_agents_git(tmp_path: Path, outside: Path, left_by_the_agent):
    fixture = tmp_path / "fixture"
    fixture.mkdir()
    (fixture / "a.py").write_text("one\n")
    ws = provision_workspace(str(fixture), ignore_globs=())
    try:
        (ws.path / "a.py").write_text("two\n")
        (ws.path / "new.py").write_text("new\n")
        _LEFT_BY_THE_AGENT[left_by_the_agent](ws.path, outside)

        captured = capture_diff(ws, max_diff_bytes=1 << 20)
    finally:
        ws.remove()

    assert [entry.name for entry in outside.iterdir()] == ["tool.sh"]
    assert captured.changed_files["modified"] == ["a.py"]
    assert "new.py" in captured.changed_files["added"]
    found = patch_files(captured.patch_bytes.decode("utf-8", "replace"))
    lines_changed = {file.path: (file.added, file.removed) for file in found}
    assert lines_changed["a.py"] == (1, 1)
    assert lines_changed["new.py"] == (1, 0)


def test_a_repository_that_came_with_the_fixture_is_not_asked_for_its_status(
    tmp_path: Path, outside: Path
):
    fixture = tmp_path / "fixture"
    fixture.mkdir()
    (fixture / "a.py").write_text("one\n")
    # Read as a pattern, this folder's name would also keep `new.py` out of the diff.
    _make_repository(fixture / "n[e]w.py")
    ws = provision_workspace(str(fixture), ignore_globs=())
    try:
        (ws.path / "a.py").write_text("two\n")
        (ws.path / "new.py").write_text("new\n")
        _set_a_file_watcher(ws.path / "n[e]w.py", outside)

        captured = capture_diff(ws, max_diff_bytes=1 << 20)
    finally:
        ws.remove()

    assert [entry.name for entry in outside.iterdir()] == ["tool.sh"]
    assert captured.changed_files == {"added": ["new.py"], "modified": ["a.py"], "deleted": []}


def test_a_fixture_repository_moved_behind_a_link_does_not_stop_the_capture(tmp_path: Path):
    fixture = tmp_path / "fixture"
    (fixture / "deps").mkdir(parents=True)
    _make_repository(fixture / "deps" / "v")
    ws = provision_workspace(str(fixture), ignore_globs=())
    try:
        (ws.path / "deps").rename(ws.path / "moved")
        (ws.path / "deps").symlink_to("moved")

        captured = capture_diff(ws, max_diff_bytes=1 << 20)
    finally:
        ws.remove()

    assert "deps" in captured.changed_files["added"]
    assert captured.changed_files["deleted"] == ["deps/v"]


def test_files_of_a_repository_the_agent_made_are_captured_and_present_at_grading(
    tmp_path: Path, outside: Path
):
    fixture = tmp_path / "fixture"
    fixture.mkdir()
    (fixture / "a.py").write_text("one\n")
    ws = provision_workspace(str(fixture), ignore_globs=())
    try:
        _make_repository(ws.path / "committed")
        (ws.path / "committed" / "one.py").write_text("1\n")
        _make_repository(ws.path / "committed" / "inner")
        (ws.path / "committed" / "inner" / "deep.py").write_text("2\n")
        # What `cargo new` and `git init` leave: a repository with no commit.
        (ws.path / "fresh").mkdir()
        _git_as_agent(ws.path / "fresh", "init", "-q")
        (ws.path / "fresh" / "main.rs").write_text("fn main() {}\n")
        _set_a_file_watcher(ws.path / "committed", outside)

        captured = capture_diff(ws, max_diff_bytes=1 << 20)

        # The agent's repositories are as it left them.
        for repository in ("committed", "committed/inner", "fresh"):
            assert (ws.path / repository / ".git" / "HEAD").is_file()
        baseline_tree_sha = ws.baseline_tree_sha
    finally:
        ws.remove()

    assert captured.changed_files["added"] == [
        "committed/inner/deep.py",
        "committed/one.py",
        "fresh/main.rs",
    ]
    assert captured.not_captured == []
    assert [entry.name for entry in outside.iterdir()] == ["tool.sh"]

    patch_path = tmp_path / "diff.patch"
    patch_path.write_bytes(captured.patch_bytes)
    graded = materialize_for_grading(str(fixture), baseline_tree_sha, (), patch_path)
    try:
        assert (graded / "committed" / "inner" / "deep.py").read_text() == "2\n"
        assert (graded / "fresh" / "main.rs").read_text() == "fn main() {}\n"
    finally:
        shutil.rmtree(graded, ignore_errors=True)


def test_files_left_out_of_the_diff_are_listed(tmp_path: Path):
    fixture = tmp_path / "fixture"
    (fixture / "node_modules" / "pkg").mkdir(parents=True)
    (fixture / "a.py").write_text("one\n")
    (fixture / ".gitignore").write_text("dist/\nlocal.cfg\n.env\n")
    # Ignored files the fixture comes with. Only what the agent adds or changes is a gap.
    (fixture / "dist").mkdir()
    (fixture / "dist" / "old.js").write_text("built before\n")
    (fixture / "local.cfg").write_text("debug = false\n")
    (fixture / ".env").write_text("KEY=1\n")
    ws = provision_workspace(str(fixture), ignore_globs=("node_modules",))
    try:
        (ws.path / "dist" / "out.js").write_text("built\n")
        # A link to a folder is neither entered nor passed over.
        (ws.path / "dist" / "link").symlink_to(ws.path / "node_modules")
        # The config's globs hold inside a folder a `.gitignore` matches too.
        (ws.path / "dist" / "node_modules" / "pkg").mkdir(parents=True)
        (ws.path / "dist" / "node_modules" / "pkg" / "x.js").write_text("ignored\n")
        (ws.path / "local.cfg").write_text("debug = true and more\n")
        # An ignored folder with no file of its own, only a folder.
        (ws.path / "cache" / "sub").mkdir(parents=True)
        (ws.path / "cache" / "sub" / "f.bin").write_text("cached\n")
        (ws.path / ".gitignore").write_text("dist/\nlocal.cfg\n.env\nsecret.txt\ncache/\n")
        (ws.path / "secret.txt").write_text("hidden\n")
        # Under one of the config's own ignore_globs: left out by sift's choice, not a gap.
        (ws.path / "node_modules" / "pkg" / "extra.js").write_text("ignored\n")
        # git refuses any path with a folder named like its own, whatever the letter case.
        (ws.path / "tools" / ".GIT").mkdir(parents=True)
        (ws.path / "tools" / ".GIT" / "x.txt").write_text("x\n")
        (ws.path / "tools" / "kept.py").write_text("kept\n")

        captured = capture_diff(ws, max_diff_bytes=1 << 20)
    finally:
        ws.remove()

    assert captured.changed_files == {
        "added": ["tools/kept.py"],
        "modified": [".gitignore"],
        "deleted": [],
    }
    assert captured.ignored == [
        "cache/sub/f.bin",
        "dist/link",
        "dist/out.js",
        "local.cfg",
        "secret.txt",
    ]
    # Where file names ignore case, git takes `tools/.GIT` for a `.git` and does not list it.
    if sys.platform == "linux":
        assert captured.not_captured == ["tools/.GIT/x.txt"]


def test_a_repository_put_where_a_file_was_is_captured(tmp_path: Path):
    fixture = tmp_path / "fixture"
    (fixture / "pkg").mkdir(parents=True)
    (fixture / "a.py").write_text("one\n")
    (fixture / "pkg" / "m.py").write_text("two\n")
    ws = provision_workspace(str(fixture), ignore_globs=())
    try:
        # git does not list these as new: the names are in its index already.
        (ws.path / "a.py").unlink()
        _make_repository(ws.path / "a.py")
        (ws.path / "a.py" / "hidden.py").write_text("hidden\n")
        (ws.path / "pkg" / "m.py").unlink()
        (ws.path / "pkg" / "m.py").mkdir()
        _git_as_agent(ws.path / "pkg" / "m.py", "init", "-q")
        (ws.path / "pkg" / "m.py" / "fresh.py").write_text("fresh\n")

        captured = capture_diff(ws, max_diff_bytes=1 << 20)
    finally:
        ws.remove()

    assert captured.changed_files == {
        "added": ["a.py/hidden.py", "pkg/m.py/fresh.py"],
        "modified": [],
        "deleted": ["a.py", "pkg/m.py"],
    }
    assert captured.not_captured == []


@pytest.mark.skipif(os.name != "posix" or os.geteuid() == 0, reason="needs file permissions")
def test_what_git_cannot_reach_is_reported_and_the_rest_captured(tmp_path: Path):
    fixture = tmp_path / "fixture"
    fixture.mkdir()
    (fixture / "a.py").write_text("one\n")
    ws = provision_workspace(str(fixture), ignore_globs=())
    locked = [ws.path / "stuck", ws.path / "closed", ws.path / "odd\nname"]
    try:
        # A repository whose `.git` cannot be moved out, and two folders nobody may open.
        _make_repository(ws.path / "stuck")
        (ws.path / "stuck" / "s.py").write_text("s\n")
        for closed in locked[1:]:
            closed.mkdir()
            (closed / "payload.py").write_text("p\n")
        (ws.path / "new.py").write_text("new\n")
        locked[0].chmod(0o555)
        locked[1].chmod(0o000)
        locked[2].chmod(0o000)

        captured = capture_diff(ws, max_diff_bytes=1 << 20)
    finally:
        for folder in locked:
            folder.chmod(0o755)
        ws.remove()

    assert captured.changed_files["added"] == ["new.py"]
    assert captured.not_captured == ["closed/", "odd\nname/", "stuck/"]


def test_an_agents_repository_is_put_back_when_the_capture_fails(tmp_path: Path, monkeypatch):
    fixture = tmp_path / "fixture"
    fixture.mkdir()
    (fixture / "a.py").write_text("one\n")
    ws = provision_workspace(str(fixture), ignore_globs=())
    run_git = workspace_module._git

    def git_that_times_out_on_diff(args, *rest, **options):
        if args[0] == "diff":
            raise subprocess.TimeoutExpired(args, 600)
        return run_git(args, *rest, **options)

    try:
        _make_repository(ws.path / "nested")
        _make_repository(ws.path / "nested" / "inner")
        monkeypatch.setattr(workspace_module, "_git", git_that_times_out_on_diff)

        with pytest.raises(subprocess.TimeoutExpired):
            capture_diff(ws, max_diff_bytes=1 << 20)

        assert (ws.path / "nested" / ".git" / "HEAD").is_file()
        assert (ws.path / "nested" / "inner" / ".git" / "HEAD").is_file()
    finally:
        ws.remove()


@pytest.mark.parametrize("how", ["rewritten", "a tracked file moved onto it"])
def test_a_fixture_file_the_agent_stops_ignoring_is_there_at_grading(tmp_path: Path, how: str):
    fixture = tmp_path / "fixture"
    (fixture / "dist").mkdir(parents=True)
    (fixture / ".gitignore").write_text("dist/\n")
    (fixture / "dist" / "o.js").write_text("built\n")
    (fixture / "src.js").write_text("rebuilt\n" * 20)
    ws = provision_workspace(str(fixture), ignore_globs=())
    try:
        (ws.path / ".gitignore").write_text("")
        if how == "rewritten":
            (ws.path / "dist" / "o.js").write_text("rebuilt\n" * 20)
        else:
            # git writes this as a rename, not as a new file.
            (ws.path / "src.js").replace(ws.path / "dist" / "o.js")
        captured = capture_diff(ws, max_diff_bytes=1 << 20)
        baseline_tree_sha = ws.baseline_tree_sha
    finally:
        ws.remove()
    assert captured.changed_files["added"] == ["dist/o.js"]

    # The fresh copy of the fixture holds dist/o.js too, where the patch creates it.
    patch_path = tmp_path / "diff.patch"
    patch_path.write_bytes(captured.patch_bytes)
    graded = materialize_for_grading(str(fixture), baseline_tree_sha, (), patch_path)
    try:
        assert (graded / "dist" / "o.js").read_text() == "rebuilt\n" * 20
    finally:
        shutil.rmtree(graded, ignore_errors=True)


def test_the_users_own_git_settings_do_not_reach_the_workspace(tmp_path: Path, monkeypatch):
    """A sift started from a git hook inherits GIT_DIR, and a user may keep attributes."""
    users_repository = tmp_path / "users"
    _make_repository(users_repository)
    users_git = ["git", "--git-dir", str(users_repository / ".git")]
    commits_before = subprocess.check_output([*users_git, "rev-list", "--all"])
    (tmp_path / "xdg" / "git").mkdir(parents=True)
    (tmp_path / "xdg" / "git" / "attributes").write_text("*.py -diff\n")
    fixture = tmp_path / "fixture"
    fixture.mkdir()
    (fixture / "a.py").write_text("one\n")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.setenv("GIT_DIR", str(users_repository / ".git"))

    ws = provision_workspace(str(fixture), ignore_globs=())
    try:
        (ws.path / "a.py").write_text("two\n")
        captured = capture_diff(ws, max_diff_bytes=1 << 20)
    finally:
        ws.remove()

    assert subprocess.check_output([*users_git, "rev-list", "--all"]) == commits_before
    (changed,) = patch_files(captured.patch_bytes.decode("utf-8", "replace"))
    assert (changed.path, changed.added, changed.removed) == ("a.py", 1, 1)


@pytest.mark.parametrize("left_by_agent", ["hidden", "hidden/test_a.py/own.py"])
def test_an_overlay_file_takes_its_path_from_whatever_the_agent_left_there(
    tmp_path: Path, left_by_agent: str
):
    fixture = _make_fixture_repo(tmp_path / "fixture")
    overlay = tmp_path / "overlay"
    (overlay / "hidden").mkdir(parents=True)
    (overlay / "hidden" / "test_a.py").write_text("assert True\n")
    ws = provision_workspace(str(fixture), ignore_globs=())
    try:
        (ws.path / left_by_agent).parent.mkdir(parents=True, exist_ok=True)
        (ws.path / left_by_agent).write_text("the agent's\n")
        captured = capture_diff(ws, max_diff_bytes=1 << 20)
    finally:
        ws.remove()
    patch = tmp_path / "diff.patch"
    patch.write_bytes(captured.patch_bytes)

    graded = materialize_for_grading(
        str(fixture), ws.baseline_tree_sha, (), patch, overlay_dir=overlay
    )

    try:
        assert (graded / "hidden" / "test_a.py").read_text() == "assert True\n"
    finally:
        remove_folder(graded, ignore_errors=True)


def test_materialize_rejects_overlay_symlinks(tmp_path: Path):
    # Git for Windows writes a link in a patch as a text file, which the overlay replaces.
    link_is_refused = (
        nullcontext()
        if os.name == "nt"
        else pytest.raises(MaterializeError, match="overlay target traverses symlink")
    )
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
        ws1.remove()

    patch1 = tmp_path / "symlink_file.patch"
    patch1.write_bytes(diff1.patch_bytes)

    with link_is_refused:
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
        ws2.remove()

    patch2 = tmp_path / "symlink_dir.patch"
    patch2.write_bytes(diff2.patch_bytes)

    with link_is_refused:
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

