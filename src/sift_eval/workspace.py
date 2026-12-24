from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path

from sift_eval.models import DEFAULT_IGNORE_GLOBS


class WorkspaceError(Exception):
    """Pre-run workspace provisioning error (classifies trial as infra_error)."""


class MaterializeError(Exception):
    """Grading workspace materialization error (classifies check as error)."""


@dataclass(frozen=True)
class ProvisionedWorkspace:
    path: Path
    baseline_tree_sha: str
    baseline_commit_sha: str
    source: str
    # sift's own copy of the repository, outside the workspace and so outside what a sandbox
    # gives the agent. The `.git` in the workspace is the agent's to use and to break: the
    # diff is read with this one, so nothing the agent leaves there is obeyed or believed.
    baseline_git_dir: Path

    def remove(self) -> None:
        shutil.rmtree(self.path, ignore_errors=True)
        shutil.rmtree(self.baseline_git_dir, ignore_errors=True)


@dataclass(frozen=True)
class CapturedDiff:
    changed_files: dict[str, list[str]]
    patch_bytes: bytes
    has_diff: bool
    truncated: bool
    ignored: list[str] = field(default_factory=list)
    """Paths a `.gitignore` in the workspace kept out of the diff, a folder for all in it."""
    not_captured: list[str] = field(default_factory=list)
    """Paths git could not take into the diff."""


def _git(
    args: Sequence[str],
    cwd: Path,
    *,
    check: bool = True,
    input_bytes: bytes | None = None,
    git_dir: Path | None = None,
    timeout_secs: float | None = None,
) -> subprocess.CompletedProcess[bytes]:
    """Run git in `cwd`, on the repository there or, with `git_dir`, on that one."""
    # git sets GIT_DIR and GIT_INDEX_FILE for a hook and for `rebase --exec`. Inherited by
    # a sift started from one, they point every call here at the user's own repository.
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env["GIT_CONFIG_GLOBAL"] = "/dev/null"
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["GIT_TERMINAL_PROMPT"] = "0"
    if git_dir is not None:
        env["GIT_DIR"] = str(git_dir)
        env["GIT_WORK_TREE"] = str(cwd)
    return subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        env=env,
        input=input_bytes,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=check,
        timeout=timeout_secs,
    )


def _copy_dir_cow(src: Path, dst: Path) -> None:
    """Copy src directory whole into dst (excluding top-level .git), using CoW when available."""
    dst.mkdir(parents=True, exist_ok=True)
    for child in src.iterdir():
        if child.name == ".git":
            continue
        target = dst / child.name
        copied = False
        if sys.platform.startswith("linux"):
            res = subprocess.run(
                ["cp", "-a", "--reflink=auto", str(child), str(target)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            copied = res.returncode == 0
        elif sys.platform == "darwin":
            res = subprocess.run(
                ["cp", "-cR", str(child), str(target)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            copied = res.returncode == 0
        if not copied:
            if child.is_dir() and not child.is_symlink():
                shutil.copytree(child, target, symlinks=True)
            else:
                shutil.copy2(child, target, follow_symlinks=False)


def _populate_from_source(source: str, dst: Path) -> None:
    try:
        src_path = Path(source)
        if src_path.is_dir():
            _copy_dir_cow(src_path, dst)
            return
        if "@" in source:
            repo_part, ref = source.rsplit("@", 1)
            repo_path = Path(repo_part)
            if not repo_path.is_dir():
                raise WorkspaceError(f"Workspace git repository not found: {repo_path}")
            res = _git(["archive", "--format=tar", ref], cwd=repo_path, check=False)
            if res.returncode != 0:
                raise WorkspaceError(
                    f"git archive failed for {source}: {res.stderr.decode('utf-8', 'replace').strip()}"
                )
            dst.mkdir(parents=True, exist_ok=True)
            with tarfile.open(fileobj=BytesIO(res.stdout), mode="r:") as tf:
                tf.extractall(path=dst, filter="data")
        else:
            raise WorkspaceError(f"Workspace directory not found: {src_path}")
    except (OSError, shutil.Error, tarfile.TarError) as exc:
        raise WorkspaceError(f"Failed populating workspace from {source}: {exc}") from exc


def _init_clean_baseline(ws_dir: Path, ignore_globs: Sequence[str]) -> tuple[str, str]:
    try:
        _git(["init", "-q"], cwd=ws_dir)
        _git(["config", "user.name", "sift"], cwd=ws_dir)
        _git(["config", "user.email", "sift@local"], cwd=ws_dir)
        _git(["config", "core.autocrlf", "false"], cwd=ws_dir)
        _git(["config", "core.excludesFile", os.devnull], cwd=ws_dir)
        # Not covered by GIT_CONFIG_GLOBAL: git reads ~/.config/git/attributes regardless.
        _git(["config", "core.attributesFile", os.devnull], cwd=ws_dir)

        exclude_file = ws_dir / ".git" / "info" / "exclude"
        exclude_file.parent.mkdir(parents=True, exist_ok=True)
        lines = [g.strip() for g in ignore_globs if g.strip() and g.strip() != ".git"]
        exclude_file.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")

        _git(["add", "-A"], cwd=ws_dir)
        _git(["commit", "-q", "--no-gpg-sign", "--no-verify", "--allow-empty", "-m", "baseline"], cwd=ws_dir)
        tree_res = _git(["rev-parse", "HEAD^{tree}"], cwd=ws_dir)
        commit_res = _git(["rev-parse", "HEAD"], cwd=ws_dir)
        tree_sha = tree_res.stdout.decode("utf-8").strip()
        commit_sha = commit_res.stdout.decode("utf-8").strip()
        _git(["update-ref", "refs/sift/baseline", commit_sha], cwd=ws_dir)
        return tree_sha, commit_sha
    except subprocess.CalledProcessError as exc:
        msg = exc.stderr.decode("utf-8", "replace").strip()
        raise WorkspaceError(f"Failed initializing baseline git repo: {msg}") from exc
    except OSError as exc:
        raise WorkspaceError(f"Failed initializing baseline git repo: {exc}") from exc


def _copy_and_commit(source: str, ignore_globs: Sequence[str]) -> tuple[Path, str, str]:
    """A fresh copy of the source as a one-commit repository: its folder, tree id, commit id."""
    ws_dir = Path(tempfile.mkdtemp(prefix="sift-ws-")).resolve()
    try:
        _populate_from_source(source, ws_dir)
        tree_sha, commit_sha = _init_clean_baseline(ws_dir, ignore_globs)
    except Exception:
        shutil.rmtree(ws_dir, ignore_errors=True)
        raise
    return ws_dir, tree_sha, commit_sha


def provision_workspace(
    source: str,
    ignore_globs: Sequence[str] = DEFAULT_IGNORE_GLOBS,
) -> ProvisionedWorkspace:
    ws_dir, tree_sha, commit_sha = _copy_and_commit(source, ignore_globs)
    git_dir: Path | None = None
    try:
        git_dir = Path(tempfile.mkdtemp(prefix="sift-git-")).resolve()
        _copy_dir_cow(ws_dir / ".git", git_dir)
    except BaseException as exc:
        shutil.rmtree(ws_dir, ignore_errors=True)
        if git_dir is not None:
            shutil.rmtree(git_dir, ignore_errors=True)
        if isinstance(exc, (OSError, shutil.Error)):
            raise WorkspaceError(f"Failed copying the baseline repository: {exc}") from exc
        raise
    return ProvisionedWorkspace(
        path=ws_dir,
        baseline_tree_sha=tree_sha,
        baseline_commit_sha=commit_sha,
        source=source,
        baseline_git_dir=git_dir,
    )


# A FIFO the agent leaves where git reads a file (`.gitignore` is enough) would otherwise
# hold the whole `sift run` open for good.
_CAPTURE_TIMEOUT_SECS = 600.0


def _nested_repositories_in(tree_listing: bytes) -> list[str]:
    """Paths of the repositories inside a tree, from `git ls-tree -r -z`."""
    paths = []
    for entry in tree_listing.split(b"\x00"):
        details, _, path = entry.partition(b"\t")
        if details.startswith(b"160000 "):
            paths.append(path.decode("utf-8", "surrogateescape"))
    return paths


def _listed_paths(listing: bytes) -> list[str]:
    """The paths in the output of a git command run with `-z`."""
    return [path.decode("utf-8", "replace") for path in listing.split(b"\x00") if path]


_GitCall = Callable[..., "subprocess.CompletedProcess[bytes]"]

# How many repositories deep, one inside the other, sift looks before it stops.
_MAX_REPOSITORY_DEPTH = 16


@contextmanager
def _agent_repositories_set_aside(
    ws: ProvisionedWorkspace, git: _GitCall, excludes: Sequence[str]
) -> Iterator[list[str]]:
    """Take the `.git` out of each repository the agent made in the workspace, until exit.

    git records a repository it meets inside another as one entry that names a commit,
    with none of its files, and fails on one that has no commit. Without its `.git` such
    a folder is an ordinary one. Nothing in that `.git` is read: it is moved into sift's
    own git folder, which is outside the workspace, and moved back afterwards.

    Yields the repositories whose `.git` could not be moved.
    """
    aside_root = ws.baseline_git_dir / "sift-aside"
    moved: list[tuple[Path, Path]] = []
    stuck: list[str] = []
    try:
        # A repository inside one just set aside shows only on the next listing.
        for depth in range(_MAX_REPOSITORY_DEPTH + 1):
            skip_stuck = [f":(exclude,top,literal){path}" for path in stuck]
            listing = git(
                "ls-files", "-o", "--exclude-standard", "-z", "--", ".", *excludes, *skip_stuck
            ).stdout
            # Without --directory, git names a folder only when it is a repository.
            repositories = [
                os.fsdecode(entry[:-1]) for entry in listing.split(b"\x00") if entry.endswith(b"/")
            ]
            if not repositories:
                break
            if depth == _MAX_REPOSITORY_DEPTH:
                stuck.extend(repositories)
                break
            for repository in repositories:
                agents_git = ws.path / repository / ".git"
                kept_at = aside_root / str(len(moved))
                try:
                    aside_root.mkdir(exist_ok=True)
                    os.rename(agents_git, kept_at)
                except OSError:
                    stuck.append(repository)
                else:
                    moved.append((agents_git, kept_at))
        yield stuck
    finally:
        for agents_git, kept_at in reversed(moved):
            # The trial is over and the diff is what counts: a `.git` that will not go
            # back stays in sift's folder and is removed with it.
            with suppress(OSError):
                os.rename(kept_at, agents_git)


def _left_out_by_gitignore(git: _GitCall, git_dir: Path) -> list[str]:
    """Paths a `.gitignore` in the workspace keeps out of the diff, a folder for all in it.

    Paths under the config's own `ignore_globs` are not among them: the eval's author
    chose to leave those out.
    """

    def ignored(*rules: str) -> list[str]:
        return _listed_paths(git("ls-files", "-o", "-i", "--directory", "-z", *rules).stdout)

    by_any_rule = ignored("--exclude-standard")
    by_config = ignored(f"--exclude-from={git_dir / 'info' / 'exclude'}")
    config_folders = tuple(path for path in by_config if path.endswith("/"))
    return [
        path
        for path in by_any_rule
        if path not in by_config and not path.startswith(config_folders)
    ]


def capture_diff(ws: ProvisionedWorkspace, *, max_diff_bytes: int) -> CapturedDiff:
    """What the workspace holds that its baseline commit does not.

    Raises OSError or subprocess.SubprocessError when git fails or runs out of time.
    """

    def git(*args: str) -> subprocess.CompletedProcess[bytes]:
        return _git(
            args, cwd=ws.path, git_dir=ws.baseline_git_dir, timeout_secs=_CAPTURE_TIMEOUT_SECS
        )

    ref = ws.baseline_commit_sha
    # An index with no file sizes or times in it, so that every file is read: none is taken
    # as unchanged because its size and times are what they were.
    git("read-tree", ref)
    # For a repository that sits inside the workspace, git asks that repository's own git
    # for its status, under the config in its `.git`, which is the agent's to write. `git
    # add` does so for each one already in the index, hence the excludes; `git diff` does so
    # unless told to compare commits only.
    nested = _nested_repositories_in(git("ls-tree", "-r", "-z", ref).stdout)
    excludes = [
        f":(exclude,top,literal){path}"
        for path in nested
        # git refuses a pathspec that reaches through a symlink, and has nothing to ask
        # of a repository it cannot reach.
        if not any((ws.path / parent).is_symlink() for parent in Path(path).parents)
    ]
    diff = ("diff", "--ignore-submodules=dirty")
    with _agent_repositories_set_aside(ws, git, excludes) as stuck:
        excludes += [f":(exclude,top,literal){path}" for path in stuck]
        # With --ignore-errors a path git refuses, such as one through a folder named
        # `.GIT`, is left out and the rest are still added.
        add_res = _git(
            ["add", "-N", "--ignore-errors", "--", ".", *excludes],
            cwd=ws.path,
            check=False,
            git_dir=ws.baseline_git_dir,
            timeout_secs=_CAPTURE_TIMEOUT_SECS,
        )
        untracked = ("ls-files", "-o", "--exclude-standard", "-z")
        not_added = _listed_paths(git(*untracked, "--", ".", *excludes).stdout)
        if add_res.returncode != 0 and not not_added:
            raise subprocess.CalledProcessError(
                add_res.returncode, add_res.args, add_res.stdout, add_res.stderr
            )
        status_res = git(*diff, "--name-status", "-z", ref)
        diff_res = git(*diff, "--binary", ref)
        ignored = _left_out_by_gitignore(git, ws.baseline_git_dir)

    added: list[str] = []
    modified: list[str] = []
    deleted: list[str] = []

    tokens = status_res.stdout.split(b"\x00")
    i = 0
    while i < len(tokens):
        status_b = tokens[i]
        i += 1
        if not status_b:
            continue
        status = status_b.decode("utf-8", "replace")
        if status.startswith(("R", "C")):
            if i + 1 >= len(tokens):
                break
            old_path = tokens[i].decode("utf-8", "replace")
            new_path = tokens[i + 1].decode("utf-8", "replace")
            i += 2
            if status.startswith("R"):
                deleted.append(old_path)
            added.append(new_path)
            continue
        if i >= len(tokens):
            break
        path_str = tokens[i].decode("utf-8", "replace")
        i += 1
        if status == "A":
            added.append(path_str)
        elif status == "D":
            deleted.append(path_str)
        else:
            modified.append(path_str)

    raw_patch = diff_res.stdout
    truncated = len(raw_patch) > max_diff_bytes
    patch_bytes = raw_patch[:max_diff_bytes] if truncated else raw_patch
    has_diff = bool(patch_bytes or added or modified or deleted)
    return CapturedDiff(
        changed_files={
            "added": sorted(set(added)),
            "modified": sorted(set(modified)),
            "deleted": sorted(set(deleted)),
        },
        patch_bytes=patch_bytes,
        has_diff=has_diff,
        truncated=truncated,
        ignored=ignored,
        not_captured=sorted([*not_added, *(f"{path}/" for path in stuck)]),
    )


def materialize_for_grading(
    source: str,
    baseline_tree_sha: str,
    ignore_globs: Sequence[str],
    diff_patch_path: Path | None,
    *,
    overlay_dir: Path | None = None,
) -> Path:
    try:
        ws_path, rebuilt_tree_sha, _ = _copy_and_commit(source, ignore_globs)
    except WorkspaceError as exc:
        raise MaterializeError(str(exc)) from exc

    try:
        if rebuilt_tree_sha != baseline_tree_sha:
            raise MaterializeError(
                f"baseline tree mismatch: expected {baseline_tree_sha}, got {rebuilt_tree_sha}"
            )
        if diff_patch_path is not None and diff_patch_path.is_file():
            patch_bytes = diff_patch_path.read_bytes()
            if patch_bytes.strip():
                res = _git(
                    ["apply", "--allow-empty", "--whitespace=nowarn", "-"],
                    cwd=ws_path,
                    check=False,
                    input_bytes=patch_bytes,
                )
                if res.returncode != 0:
                    err = res.stderr.decode("utf-8", "replace").strip()
                    raise MaterializeError(f"git apply failed: {err}")
        if overlay_dir is not None and overlay_dir.is_dir():
            ws_root = ws_path.resolve()
            for src_file in overlay_dir.rglob("*"):
                if src_file.is_file():
                    rel = src_file.relative_to(overlay_dir)
                    cur = ws_path
                    for part in rel.parts:
                        cur = cur / part
                        if cur.is_symlink():
                            raise MaterializeError(
                                f"overlay target traverses symlink: {rel.as_posix()}"
                            )
                    dst_file = ws_path / rel
                    dst_file.parent.mkdir(parents=True, exist_ok=True)
                    if not dst_file.parent.resolve().is_relative_to(ws_root):
                        raise MaterializeError(
                            f"overlay target escapes workspace: {rel.as_posix()}"
                        )
                    shutil.copy2(src_file, dst_file)
        return ws_path
    except Exception:
        shutil.rmtree(ws_path, ignore_errors=True)
        raise
