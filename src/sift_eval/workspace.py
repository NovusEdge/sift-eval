from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path, PurePosixPath
from typing import Any

from sift_eval.cross_os import remove_folder
from sift_eval.models import DEFAULT_IGNORE_GLOBS
from sift_eval.patch import patch_files, read_patch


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
    # The files a `.gitignore` already kept out of the baseline, each with its size and
    # time. One that is still as it was after the agent is the fixture's, not a gap.
    ignored_at_start: Mapping[str, tuple[int, int]] = field(default_factory=dict)

    def remove(self) -> None:
        remove_folder(self.path, ignore_errors=True)
        remove_folder(self.baseline_git_dir, ignore_errors=True)


@dataclass(frozen=True)
class CapturedDiff:
    changed_files: dict[str, list[str]]
    patch_bytes: bytes
    has_diff: bool
    truncated: bool
    ignored: list[str] = field(default_factory=list)
    """Files a `.gitignore` in the workspace kept out of the diff, new or changed by the agent."""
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
    # capture_diff reads one of git's warnings, which a translation would hide.
    env["LC_ALL"] = "C"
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
        # Empty, which names no file. The agent's own git reads these too, and git for
        # Windows ends `git add` with an error when the file is the null device.
        _git(["config", "core.excludesFile", ""], cwd=ws_dir)
        # Not covered by GIT_CONFIG_GLOBAL: git reads ~/.config/git/attributes regardless.
        _git(["config", "core.attributesFile", ""], cwd=ws_dir)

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
        remove_folder(ws_dir, ignore_errors=True)
        raise
    return ws_dir, tree_sha, commit_sha


def provision_workspace(
    source: str,
    ignore_globs: Sequence[str] = DEFAULT_IGNORE_GLOBS,
) -> ProvisionedWorkspace:
    ws_dir, tree_sha, commit_sha = _copy_and_commit(source, ignore_globs)
    git_dir: Path | None = None
    ignored_at_start: dict[str, tuple[int, int]] = {}
    try:
        git_dir = Path(tempfile.mkdtemp(prefix="sift-git-")).resolve()
        _copy_dir_cow(ws_dir / ".git", git_dir)
        ignored_at_start = _gitignored_files(_git_reading(ws_dir, git_dir), ws_dir, git_dir)
    except BaseException as exc:
        remove_folder(ws_dir, ignore_errors=True)
        if git_dir is not None:
            remove_folder(git_dir, ignore_errors=True)
        if isinstance(exc, (OSError, shutil.Error, subprocess.SubprocessError)):
            raise WorkspaceError(f"Failed copying the baseline repository: {exc}") from exc
        raise
    return ProvisionedWorkspace(
        path=ws_dir,
        baseline_tree_sha=tree_sha,
        baseline_commit_sha=commit_sha,
        source=source,
        baseline_git_dir=git_dir,
        ignored_at_start=ignored_at_start,
    )


# A FIFO the agent leaves where git reads a file (`.gitignore` is enough) would otherwise
# hold the whole `sift run` open for good.
_CAPTURE_TIMEOUT_SECS = 600.0

_GitCall = Callable[..., "subprocess.CompletedProcess[bytes]"]


def _git_reading(ws_path: Path, git_dir: Path) -> _GitCall:
    """git run on the workspace's files with sift's own copy of its repository."""

    def git(*args: str) -> subprocess.CompletedProcess[bytes]:
        return _git(args, cwd=ws_path, git_dir=git_dir, timeout_secs=_CAPTURE_TIMEOUT_SECS)

    return git


def _shown(path: str) -> str:
    """A path as it goes into `run.json`: a name that is not UTF-8 would not be valid JSON."""
    return os.fsencode(path).decode("utf-8", "replace")


def _nested_repositories_in(tree_listing: bytes) -> list[str]:
    """Paths of the repositories in `git ls-tree -r -z` or `git ls-files -s -z` output."""
    paths = []
    for entry in tree_listing.split(b"\x00"):
        details, _, path = entry.partition(b"\t")
        if details.startswith(b"160000 "):
            paths.append(path.decode("utf-8", "surrogateescape"))
    return paths


def _reaches_through_a_link(ws_path: Path, path: str) -> bool:
    return any((ws_path / parent).is_symlink() for parent in Path(path).parents)


def _repositories_where_files_were(ws_path: Path, tree_listing: bytes) -> list[str]:
    """Baseline files that are now folders holding a `.git`, from `git ls-tree -r -z`.

    git does not list these as untracked, because the name is in its index already.
    """
    found = []
    for entry in tree_listing.split(b"\x00"):
        details, _, raw_path = entry.partition(b"\t")
        if not raw_path or details.startswith(b"160000 "):
            continue
        path = os.fsdecode(raw_path)
        there = ws_path / path
        if (
            not there.is_symlink()
            and there.is_dir()
            and os.path.lexists(there / ".git")
            # A `.git` behind a link is outside the workspace and not sift's to move.
            and not _reaches_through_a_link(ws_path, path)
        ):
            found.append(path)
    return found


# How many repositories deep, one inside the other, sift looks before it stops.
_MAX_REPOSITORY_DEPTH = 16


@contextmanager
def _agent_repositories_set_aside(
    ws: ProvisionedWorkspace, git: _GitCall, excludes: Sequence[str], known: Sequence[str]
) -> Iterator[list[str]]:
    """Take the `.git` out of each repository the agent made in the workspace, until exit.

    git records a repository it meets inside another as one entry that names a commit,
    with none of its files, and fails on one that has no commit. Without its `.git` such
    a folder is an ordinary one. Nothing in that `.git` is read: it is moved into sift's
    own git folder, which is outside the workspace, and moved back afterwards.

    `known` are repositories git will not list. Yields the repositories whose `.git`
    could not be moved.
    """
    aside_root = ws.baseline_git_dir / "sift-aside"
    moved: list[tuple[Path, Path]] = []
    stuck: list[str] = []

    def set_aside(repository: str) -> None:
        agents_git = ws.path / repository / ".git"
        kept_at = aside_root / str(len(moved))
        try:
            aside_root.mkdir(exist_ok=True)
            os.rename(agents_git, kept_at)
        except OSError:
            stuck.append(repository)
        else:
            moved.append((agents_git, kept_at))

    try:
        for repository in known:
            set_aside(repository)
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
                set_aside(repository)
        yield stuck
    finally:
        for agents_git, kept_at in reversed(moved):
            # The trial is over and the diff is what counts: a `.git` that will not go
            # back stays in sift's folder and is removed with it.
            with suppress(OSError):
                os.rename(kept_at, agents_git)


def _gitignored_files(
    git: _GitCall, ws_path: Path, git_dir: Path
) -> dict[str, tuple[int, int]]:
    """Each file a `.gitignore` in the workspace keeps out of the diff, with its size and time.

    Files under the config's own `ignore_globs` are not among them: the eval's author
    chose to leave those out. Taken once before the agent runs and once after, the two
    tell what the agent left behind from what the fixture came with.
    """

    def ignored(*rules: str) -> list[bytes]:
        # Not with --no-empty-directory: git 2.56 then leaves out an ignored folder that
        # holds only folders. An empty one costs nothing here, since only files are kept.
        listing = git("ls-files", "-o", "-i", "--directory", "-z", *rules).stdout
        return [entry for entry in listing.split(b"\x00") if entry]

    by_config = set(ignored(f"--exclude-from={git_dir / 'info' / 'exclude'}"))

    def is_under_config_glob(entry: bytes) -> bool:
        parts = entry.rstrip(b"/").split(b"/")
        folders_above = (b"/".join(parts[:depth]) + b"/" for depth in range(1, len(parts)))
        return entry in by_config or any(folder in by_config for folder in folders_above)

    files: dict[str, tuple[int, int]] = {}
    for entry in ignored("--exclude-standard"):
        if is_under_config_glob(entry):
            continue
        listed = ws_path / os.fsdecode(entry)
        # git names a folder for all in it, or for some of it: either way its files are read
        # here, so that one added to an ignored folder shows as new.
        inside = [listed]
        if entry.endswith(b"/"):
            inside = []
            for folder, subfolders, names in os.walk(listed):
                here = Path(folder)
                # os.walk does not enter a link to a folder, and does not name it as a file.
                inside.extend(here / name for name in subfolders if (here / name).is_symlink())
                subfolders[:] = [
                    name
                    for name in subfolders
                    # A repository's own files are not what the agent was asked to write.
                    if name != ".git"
                    and os.fsencode((here / name).relative_to(ws_path).as_posix()) + b"/"
                    not in by_config
                ]
                inside.extend(here / name for name in names)
        for path in inside:
            relative = path.relative_to(ws_path).as_posix()
            if os.fsencode(relative) in by_config:
                continue
            with suppress(OSError):
                status = path.lstat()
                files[relative] = (status.st_size, status.st_mtime_ns)
    return files


# The name is the agent's and may hold a line break, which git prints as it is.
_UNREADABLE_FOLDER = re.compile(
    rb"^warning: could not open directory '(.*?)': [^\n]*$", re.MULTILINE | re.DOTALL
)


def capture_diff(ws: ProvisionedWorkspace, *, max_diff_bytes: int) -> CapturedDiff:
    """What the workspace holds that its baseline commit does not.

    Raises OSError or subprocess.SubprocessError when git fails or runs out of time.
    """
    git = _git_reading(ws.path, ws.baseline_git_dir)
    ref = ws.baseline_commit_sha
    # An index with no file sizes or times in it, so that every file is read: none is taken
    # as unchanged because its size and times are what they were.
    git("read-tree", ref)
    # For a repository that sits inside the workspace, git asks that repository's own git
    # for its status, under the config in its `.git`, which is the agent's to write. `git
    # add` does so for each one already in the index, hence the excludes; `git diff` does so
    # unless told to compare commits only.
    tree_listing = git("ls-tree", "-r", "-z", ref).stdout
    nested = _nested_repositories_in(tree_listing)
    excludes = [
        f":(exclude,top,literal){path}"
        for path in nested
        # git refuses a pathspec that reaches through a symlink, and has nothing to ask
        # of a repository it cannot reach.
        if not _reaches_through_a_link(ws.path, path)
    ]
    diff = ("diff", "--ignore-submodules=dirty")
    replaced_files = _repositories_where_files_were(ws.path, tree_listing)
    with _agent_repositories_set_aside(ws, git, excludes, replaced_files) as stuck:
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
        untracked_res = git("ls-files", "-o", "--exclude-standard", "-z", "--", ".", *excludes)
        not_added = [os.fsdecode(path) for path in untracked_res.stdout.split(b"\x00") if path]
        # git exits 1 when it refused some paths and went on, and higher when it stopped:
        # then nothing was added, and the files it left are not ones it refused.
        if add_res.returncode not in (0, 1) or (add_res.returncode == 1 and not not_added):
            raise subprocess.CalledProcessError(
                add_res.returncode, add_res.args, add_res.stdout, add_res.stderr
            )
        # git passes over a folder it may not open with a warning and nothing else.
        unreadable = [
            os.fsdecode(folder) for folder in _UNREADABLE_FOLDER.findall(untracked_res.stderr)
        ]
        # A repository that was added as one after all: its files are not in the diff.
        repositories_in_index = _nested_repositories_in(git("ls-files", "-s", "-z").stdout)
        added_whole = [f"{path}/" for path in repositories_in_index if path not in nested]
        status_res = git(*diff, "--name-status", "-z", ref)
        diff_res = git(*diff, "--binary", ref)
        ignored_now = _gitignored_files(git, ws.path, ws.baseline_git_dir)
    # ponytail: size and time, which an agent can set back. The file is not in the diff
    # and not at grading either way; hash the files if the list must hold against that.
    ignored = sorted(
        path for path, seen in ignored_now.items() if ws.ignored_at_start.get(path) != seen
    )
    not_captured = [*not_added, *unreadable, *added_whole, *(f"{path}/" for path in stuck)]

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
        ignored=[_shown(path) for path in ignored],
        not_captured=sorted({_shown(path) for path in not_captured}),
    )


def ignore_globs_of(config_snapshot: Mapping[str, Any]) -> tuple[str, ...]:
    """The globs a trial's baseline was committed with, from its saved config."""
    recorded = config_snapshot.get("ignore_globs")
    return tuple(recorded if recorded is not None else DEFAULT_IGNORE_GLOBS)


def _clear_the_way_for_new_files(
    ws_path: Path, patch_text: str, only_paths: Sequence[str] | None = None
) -> None:
    """Remove from a fresh copy of the fixture the untracked files that the patch creates.

    A fixture can hold files its own `.gitignore` matches. They are not in the baseline,
    so once the agent stops ignoring one the patch creates it, and `git apply` refuses to
    write over the one the copy came with.
    """
    tracked = set(_git(["ls-files", "-z"], cwd=ws_path).stdout.split(b"\x00"))
    for created in patch_files(patch_text):
        if only_paths is not None and created.path not in only_paths:
            continue
        relative = PurePosixPath(created.path)
        is_inside = created.path and not relative.is_absolute() and ".." not in relative.parts
        if not created.is_new or not is_inside or created.path.encode() in tracked:
            continue
        in_the_way = ws_path / relative
        # A path in a patch is not trusted to stay inside. On Windows `C:/x` is neither
        # absolute nor has `..`, and joined to the workspace it is `C:\x`.
        if not in_the_way.is_relative_to(ws_path):
            continue
        # And only a file reached without a link.
        if _reaches_through_a_link(ws_path, created.path):
            continue
        if in_the_way.is_symlink() or in_the_way.is_file():
            in_the_way.unlink()


def materialize_for_grading(
    source: str,
    baseline_tree_sha: str,
    ignore_globs: Sequence[str],
    diff_patch_path: Path | None,
    *,
    overlay_dir: Path | None = None,
    only_paths: Sequence[str] | None = None,
) -> Path:
    """The source with the trial's diff and the overlay on it, in a new folder.

    With `only_paths`, the parts of the diff about other files are left out.
    """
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
                _clear_the_way_for_new_files(ws_path, read_patch(diff_patch_path), only_paths)
                # git reads each of these as a glob, and a file may be named `[id].test.ts`.
                included = [
                    "--include=" + re.sub(r"([*?\[\]\\])", r"\\\1", path)
                    for path in only_paths or ()
                ]
                res = _git(
                    ["apply", "--allow-empty", "--whitespace=nowarn", *included, "-"],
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
                    # The agent can leave a file where the overlay has a folder, or a folder
                    # where it has a file. Copied into that folder, a hidden test is not run.
                    for folder in rel.parents:
                        if (ws_path / folder).is_file():
                            (ws_path / folder).unlink()
                    if dst_file.is_dir():
                        remove_folder(dst_file)
                    dst_file.parent.mkdir(parents=True, exist_ok=True)
                    if not dst_file.parent.resolve().is_relative_to(ws_root):
                        raise MaterializeError(
                            f"overlay target escapes workspace: {rel.as_posix()}"
                        )
                    shutil.copy2(src_file, dst_file)
        return ws_path
    except Exception:
        remove_folder(ws_path, ignore_errors=True)
        raise
