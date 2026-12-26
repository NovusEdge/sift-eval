"""Proposed changes to a task's hidden tests, the files in its overlay folder."""

from __future__ import annotations

import re
import shutil
import tempfile
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from sift_eval.file_changes import (
    FileChange,
    ProposalConflictError,
    ProposalRefusedError,
    bytes_of,
    file_sha256,
    shown_path,
    tasks_with_overlay_in,
    with_lf,
)
from sift_eval.models import GraderSpec, SuiteSpec

MOST_FILES = 20
_MAX_FILE_CHARS = 200_000
# What Windows does not take in a file's name, and the separator of its paths.
_NOT_IN_A_NAME = re.compile(r'[\\:*?"<>|\x00-\x1f]')


class _Saved(BaseModel):
    # Parts of a proposal's file, which has the same rule.
    model_config = ConfigDict(extra="forbid")


class HiddenTests(_Saved):
    """Whose hidden tests a proposal changes."""

    task: str
    grader: str
    """The one whose checks run them."""
    has_known_good: bool = False
    """Whether the task had a confirmed known run that has to pass. Only such a run tells a
    broken test from one that works, since both fail a trial in which nothing was done."""


class HiddenTestFile(BaseModel):
    """A file as an agent sends it."""

    path: str = Field(description="In the overlay, with forward slashes: tests/test_limits.py.")
    text: str = Field(description="The whole new text.")
    base_sha256: str | None = Field(
        default=None, description="From read_hidden_tests. Leave it out for a new file."
    )


class NothingDone(_Saved):
    """What the proposed tests say of a trial in which the agent did nothing."""

    task: str
    effect: Literal["fails", "passes", "not_known"] = "not_known"
    """A test that this trial passes measures nothing."""
    says: str = ""
    """Why it is not known."""

    @property
    def key(self) -> tuple[str]:
        return (self.task,)


def checks_that_run_them(grader: GraderSpec) -> list[str]:
    """The checks that see the overlay. own_tests rebuilds its workspaces without it."""
    return [
        check.name
        for check in grader.checks
        if check.needs_workspace and check.type != "own_tests"
    ]


def overlay_of(suite: SuiteSpec, task_name: str) -> Path:
    """The folder with the task's hidden tests, when a proposal can change it."""
    task = suite.tasks.get(task_name)
    if task is None:
        raise ProposalRefusedError(f"The eval has no task {task_name!r}")
    if task.overlay is None:
        raise ProposalRefusedError(
            f"The task {task_name!r} has no overlay, so it has no place for hidden tests. Ask "
            f'the person to add a line such as overlay = "../hidden/{task_name}" to its file'
        )
    if task not in tasks_with_overlay_in(suite):
        raise ProposalRefusedError(
            f"The overlay of {task_name!r} lies outside the eval folder, at {task.overlay}. A "
            "proposal changes only files in the eval folder"
        )
    shared = [other.name for other in suite.tasks.values() if other.overlay == task.overlay]
    if len(shared) > 1:
        raise ProposalRefusedError(
            f"The tasks {', '.join(sorted(shared))} share one overlay, and a proposal is about "
            "the hidden tests of one task"
        )
    return task.overlay


def read_hidden_tests(suite: SuiteSpec, task: str) -> list[dict[str, str | None]]:
    """Each file of the overlay with its text, or None for one that is no text, and the
    sha256 that a change of it names."""
    overlay = overlay_of(suite, task)
    found: list[dict[str, str | None]] = []
    for path in sorted(overlay.rglob("*")):
        raw = bytes_of(path) if path.is_file() else None
        if raw is None:
            continue
        try:
            text = raw.decode("utf-8") if len(raw) <= _MAX_FILE_CHARS else None
        except UnicodeDecodeError:
            text = None
        name = path.relative_to(overlay).as_posix()
        found.append({"path": name, "text": text, "sha256": file_sha256(raw)})
    return found


def _file_in(overlay: Path, name: str) -> Path:
    parts = name.split("/")
    if _NOT_IN_A_NAME.search(name) or any(part.strip(" .") == "" for part in parts):
        raise ProposalRefusedError(
            f"{name!r} is not the path of a file in the overlay, such as tests/test_limits.py"
        )
    path = overlay.joinpath(*parts)
    if overlay not in path.resolve().parents:
        raise ProposalRefusedError(f"{name!r} leads out of the overlay")
    if path.is_dir():
        raise ProposalRefusedError(f"{name!r} is a folder")
    return path


def changes_of(suite: SuiteSpec, task: str, files: Sequence[HiddenTestFile]) -> list[FileChange]:
    """The change to save for each file whose text is not what the overlay has."""
    return changes_in(suite, overlay_of(suite, task), files)


def changes_in(
    suite: SuiteSpec, overlay: Path, files: Sequence[HiddenTestFile]
) -> list[FileChange]:
    """The same for an overlay folder that may not be there yet."""
    if len(files) > MOST_FILES:
        raise ProposalRefusedError(f"There are more than {MOST_FILES} files")
    # In any letter case: on macOS and Windows two names that differ only there are one file.
    if len({file.path.lower() for file in files}) < len(files):
        raise ProposalRefusedError("A file is named twice")
    changes = []
    for file in files:
        path = _file_in(overlay, file.path)
        if len(file.text) > _MAX_FILE_CHARS:
            raise ProposalRefusedError(f"{file.path} is over {_MAX_FILE_CHARS} characters")
        raw = bytes_of(path)
        if file.base_sha256 != (None if raw is None else file_sha256(raw)):
            raise ProposalConflictError(
                f"{file.path} is not the text with this base_sha256. Read it again, and write "
                "the change against what it holds now."
            )
        try:
            file.text.encode("utf-8")
            base_text = None if raw is None else with_lf(raw.decode("utf-8"))
        except UnicodeError as exc:
            raise ProposalRefusedError(f"{file.path} is not UTF-8 text: {exc}") from exc
        new_text = with_lf(file.text)
        if new_text != base_text:
            changes.append(
                FileChange(path=shown_path(suite, path), base_text=base_text, new_text=new_text)
            )
    if not changes:
        raise ProposalRefusedError("The files change nothing")
    return changes


@contextmanager
def suite_with_overlay(
    suite: SuiteSpec, task_name: str, texts: Mapping[str, str | None], *, alone: bool = False
) -> Iterator[SuiteSpec]:
    """The eval with these texts in the task's overlay, by the path a FileChange has, for as
    long as the block runs. The overlay is a copy. With `alone` it holds nothing else."""
    overlay = overlay_of(suite, task_name)
    with tempfile.TemporaryDirectory(prefix="sift-overlay-", ignore_cleanup_errors=True) as made:
        folder = Path(made) / "overlay"
        if overlay.is_dir() and not alone:
            shutil.copytree(overlay, folder)
        folder.mkdir(exist_ok=True)
        for name, text in texts.items():
            if text is not None:
                path = folder / Path(name).relative_to(shown_path(suite, overlay))
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding="utf-8", newline="\n")
        changed = replace(suite.tasks[task_name], overlay=folder)
        yield replace(suite, tasks={**suite.tasks, task_name: changed})
