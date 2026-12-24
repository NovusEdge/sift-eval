from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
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
    git_config: bytes
    """The `.git/config` sift wrote, kept here to put back once the agent is done."""


@dataclass(frozen=True)
class CapturedDiff:
    changed_files: dict[str, list[str]]
    patch_bytes: bytes
    has_diff: bool
    truncated: bool


def _git(
    args: Sequence[str],
    cwd: Path,
    *,
    check: bool = True,
    input_bytes: bytes | None = None,
    after_agent: bool = False,
) -> subprocess.CompletedProcess[bytes]:
    """Run git in `cwd`. `after_agent` is for a workspace an agent has had its turn in."""
    env = dict(os.environ)
    env["GIT_CONFIG_GLOBAL"] = "/dev/null"
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["GIT_TERMINAL_PROMPT"] = "0"
    if after_agent:
        # Named outright, so that with .git gone or broken git fails here and does not go
        # looking for a repository in the folders above the workspace.
        env["GIT_DIR"] = str(cwd / ".git")
        env["GIT_WORK_TREE"] = str(cwd)
        # A `commondir` file in .git would have git read its config from the folder it names.
        env["GIT_COMMON_DIR"] = env["GIT_DIR"]
        # A replace ref would stand another commit in for the baseline.
        env["GIT_NO_REPLACE_OBJECTS"] = "1"
        # A hook is a file in .git, so restoring the config does not remove one.
        args = ["-c", f"core.hooksPath={os.devnull}", *args]
    return subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        env=env,
        input=input_bytes,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=check,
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


def provision_workspace(
    source: str,
    ignore_globs: Sequence[str] = DEFAULT_IGNORE_GLOBS,
) -> ProvisionedWorkspace:
    ws_dir = Path(tempfile.mkdtemp(prefix="sift-ws-")).resolve()
    try:
        _populate_from_source(source, ws_dir)
        tree_sha, commit_sha = _init_clean_baseline(ws_dir, ignore_globs)
        return ProvisionedWorkspace(
            path=ws_dir,
            baseline_tree_sha=tree_sha,
            baseline_commit_sha=commit_sha,
            source=source,
            git_config=(ws_dir / ".git" / "config").read_bytes(),
        )
    except Exception:
        shutil.rmtree(ws_dir, ignore_errors=True)
        raise


def _restore_git_config(ws: ProvisionedWorkspace) -> None:
    """Put back the config sift wrote, whatever the agent left in its place.

    The config can name commands for git to run (an external diff, a filter, a file
    watcher) and another work tree to read, and sift runs git outside any sandbox the
    agent ran in.
    """
    git_dir = ws.path / ".git"
    if git_dir.is_symlink() or not git_dir.is_dir():
        raise OSError(f"{git_dir} is no longer a directory")
    config_path = git_dir / "config"
    # Removed, not overwritten: a write would go through a symlink to the file it points at.
    config_path.unlink(missing_ok=True)
    config_path.write_bytes(ws.git_config)


# Each flag fixes a choice git would otherwise take from a setting or an attributes file,
# so the patch has one form whatever the workspace holds.
_DIFF_FLAGS = (
    "--no-ext-diff",
    "--no-textconv",
    "--no-color",
    "--src-prefix=a/",
    "--dst-prefix=b/",
    "--find-renames",
    "--submodule=short",
    # Without it git runs `git status` inside a repository the agent made in a subfolder,
    # under that repository's own config.
    "--ignore-submodules=dirty",
)


def capture_diff(ws: ProvisionedWorkspace, *, max_diff_bytes: int) -> CapturedDiff:
    """What the workspace holds that its baseline commit does not.

    Raises OSError or CalledProcessError when the repository can no longer be read.
    """
    workspace_dir = ws.path
    _restore_git_config(ws)
    # The commit's id, not a ref: the agent can point a ref anywhere.
    ref = ws.baseline_commit_sha

    _git(["add", "-N", "."], cwd=workspace_dir, after_agent=True)
    status_res = _git(
        ["diff", *_DIFF_FLAGS, "--name-status", "-z", ref], cwd=workspace_dir, after_agent=True
    )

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

    diff_res = _git(["diff", *_DIFF_FLAGS, "--binary", ref], cwd=workspace_dir, after_agent=True)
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
        ws = provision_workspace(source, ignore_globs=ignore_globs)
    except WorkspaceError as exc:
        raise MaterializeError(str(exc)) from exc

    try:
        if ws.baseline_tree_sha != baseline_tree_sha:
            raise MaterializeError(
                f"baseline tree mismatch: expected {baseline_tree_sha}, got {ws.baseline_tree_sha}"
            )
        if diff_patch_path is not None and diff_patch_path.is_file():
            patch_bytes = diff_patch_path.read_bytes()
            if patch_bytes.strip():
                res = _git(
                    ["apply", "--allow-empty", "--whitespace=nowarn", "-"],
                    cwd=ws.path,
                    check=False,
                    input_bytes=patch_bytes,
                )
                if res.returncode != 0:
                    err = res.stderr.decode("utf-8", "replace").strip()
                    raise MaterializeError(f"git apply failed: {err}")
        if overlay_dir is not None and overlay_dir.is_dir():
            ws_root = ws.path.resolve()
            for src_file in overlay_dir.rglob("*"):
                if src_file.is_file():
                    rel = src_file.relative_to(overlay_dir)
                    cur = ws.path
                    for part in rel.parts:
                        cur = cur / part
                        if cur.is_symlink():
                            raise MaterializeError(
                                f"overlay target traverses symlink: {rel.as_posix()}"
                            )
                    dst_file = ws.path / rel
                    dst_file.parent.mkdir(parents=True, exist_ok=True)
                    if not dst_file.parent.resolve().is_relative_to(ws_root):
                        raise MaterializeError(
                            f"overlay target escapes workspace: {rel.as_posix()}"
                        )
                    shutil.copy2(src_file, dst_file)
        return ws.path
    except Exception:
        shutil.rmtree(ws.path, ignore_errors=True)
        raise
