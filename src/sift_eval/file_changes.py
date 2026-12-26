"""The files of an eval that a proposal changes: which ones it may, and writing them."""

from __future__ import annotations

import hashlib
from collections.abc import Iterable
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from sift_eval.intent import INTENT_FILE
from sift_eval.models import SuiteSpec, TaskSpec
from sift_eval.store import atomic_write_bytes, retry_while_in_use


class ProposalRefusedError(ValueError):
    """What was sent could not be accepted by anyone, whatever the proposal's state."""


class ProposalConflictError(Exception):
    """The proposal, or a file it changes, is not in the state the caller took it to be."""


class FileChange(BaseModel):
    # Part of a proposal's file, which has the same rule.
    model_config = ConfigDict(extra="forbid")

    path: str
    """In the eval folder, with forward slashes."""
    base_text: str | None
    """What the file held when the change was written, None when there was no file. Kept so
    that the diff of an accepted proposal can still be shown."""
    new_text: str
    """Both texts have "\\n" line endings, whatever the file has: git can give the same
    file other ones on the machine where the proposal is answered."""


def file_sha256(text: bytes) -> str:
    return hashlib.sha256(text).hexdigest()


def shown_path(suite: SuiteSpec, path: Path) -> str:
    return path.relative_to(suite.root_dir).as_posix()


def tasks_with_overlay_in(suite: SuiteSpec) -> list[TaskSpec]:
    """The tasks whose hidden tests lie in the eval folder."""
    return [
        task
        for task in suite.tasks.values()
        if task.overlay is not None and suite.root_dir in task.overlay.parents
    ]


def path_to_change(suite: SuiteSpec, change: FileChange) -> Path:
    """The file to change. Only intent.md, one that a grader was loaded from, one in a
    task's overlay, and a new one in tasks/ or hidden/, so a path in a proposal's file cannot
    name anything else."""
    if change.path == INTENT_FILE:
        return suite.root_dir / INTENT_FILE
    for grader in suite.graders.values():
        if grader.source_path is not None and shown_path(suite, grader.source_path) == change.path:
            return grader.source_path
    path = (suite.root_dir / change.path).resolve()
    for task in tasks_with_overlay_in(suite):
        # Resolved, so that neither ".." nor a link in the overlay leads out of it.
        if task.overlay in path.parents:
            return path
    # A new task is not in `suite` until it is accepted, and its files are all new ones.
    if change.base_text is None and (
        (path.parent == suite.root_dir / "tasks" and path.suffix == ".toml")
        or suite.root_dir / "hidden" in path.parents
    ):
        return path
    raise ProposalConflictError(
        f"{change.path} is not a grader of this eval, and not in a task's overlay"
    )


def with_lf(text: str) -> str:
    return text.replace("\r\n", "\n")


def bytes_of(path: Path) -> bytes | None:
    """None when there is no such file, which a proposal can add."""
    try:
        return retry_while_in_use(path.read_bytes)
    except FileNotFoundError:
        return None


def holds(suite: SuiteSpec, change: FileChange, text: str | None) -> bool:
    """Whether the file has this text now, or with None, whether there is no such file."""
    try:
        held = bytes_of(path_to_change(suite, change))
        if held is None or text is None:
            return held is None and text is None
        return with_lf(held.decode("utf-8")) == with_lf(text)
    except (OSError, UnicodeDecodeError, ProposalConflictError):
        return False


def replace_text(path: Path, text: str) -> None:
    """Put `text` in the file, with the line endings the file has."""
    first_line = (bytes_of(path) or b"").partition(b"\n")[0]
    if first_line.endswith(b"\r"):
        text = text.replace("\n", "\r\n")
    # resolve: a grader shared by a link is changed, not replaced by a copy.
    atomic_write_bytes(path.resolve(), text.encode("utf-8"))


def put_back(suite: SuiteSpec, changes: Iterable[FileChange]) -> None:
    """Undo an acceptance that wrote only some of its files."""
    for change in changes:
        if not holds(suite, change, change.new_text):
            continue
        path = path_to_change(suite, change)
        if change.base_text is None:
            path.unlink()
        else:
            replace_text(path, change.base_text)
