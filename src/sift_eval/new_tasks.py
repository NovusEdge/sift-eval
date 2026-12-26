"""Proposals of a new task: its file, its hidden tests and a patch that solves it."""

from __future__ import annotations

import os
import tempfile
import tomllib
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

from sift_eval.file_changes import FileChange, ProposalRefusedError, shown_path
from sift_eval.hidden_tests import HiddenTestFile, changes_in
from sift_eval.intent import read_intent, tasks_with_intent
from sift_eval.known_runs import toml_string
from sift_eval.models import SuiteSpec, TaskSpec
from sift_eval.store import _parse_task, _resolve_workspace_ref, _validate_name
from sift_eval.validate import task_path_errors

_MAX_PATCH_CHARS = 500_000


class _Saved(BaseModel):
    # Parts of a proposal's file, which has the same rule.
    model_config = ConfigDict(extra="forbid")


class NewTask(_Saved):
    """The task that a proposal adds."""

    task: str
    grader: str
    """The one that the task was tried with."""
    patch: str
    """A diff against the task's workspace that solves it."""


class ReferencePatch(_Saved):
    """What the grader says of the reference patch."""

    task: str
    effect: Literal["passes", "fails", "not_known"] = "not_known"
    says: str = ""
    """Why it does not pass, or why that is not known."""

    @property
    def key(self) -> tuple[str, str]:
        # A task's name has no space, so this is the key of nothing else that is tried.
        return ("reference patch", self.task)


def _overlay_folder(suite: SuiteSpec, name: str) -> Path:
    return suite.root_dir / "hidden" / name


def why_taken(suite: SuiteSpec, name: str, *, has_hidden_tests: bool) -> str | None:
    """Why a new task cannot have this name, or None."""
    # In any letter case: on macOS and Windows two such files are one.
    wanted = name.lower()
    try:
        files = os.listdir(suite.root_dir / "tasks")
    except FileNotFoundError:
        files = []
    if wanted in {other.lower() for other in suite.tasks} or f"{wanted}.toml" in {
        file.lower() for file in files
    }:
        return f"The eval has a task {name!r} already, or a file of that name in tasks/"
    if not has_hidden_tests:
        return None
    folder = _overlay_folder(suite, name)
    shared = any(
        task.overlay is not None
        and (
            folder == task.overlay
            or folder in task.overlay.parents
            or task.overlay in folder.parents
        )
        for task in suite.tasks.values()
    )
    if shared or folder.is_file() or any(path.is_file() for path in folder.rglob("*")):
        return f"hidden/{name} is there already, or another task uses it. Take another name"
    return None


def _source_and_ref(workspace: str) -> tuple[str, str | None]:
    if os.path.isdir(workspace) or "@" not in workspace:
        return workspace, None
    source, ref = workspace.rsplit("@", 1)
    return source, ref


def _as_written_in_tasks(suite: SuiteSpec, folder: str) -> str:
    try:
        return Path(os.path.relpath(folder, suite.root_dir / "tasks")).as_posix()
    except ValueError:
        # Another drive, on Windows.
        return folder


def _require_known_workspace(suite: SuiteSpec, workspace: str, path: Path) -> str:
    """The workspace as the new task's file holds it. Refuses one the eval does not use."""
    source, ref = _source_and_ref(_resolve_workspace_ref(workspace, path))
    declared = [suite.workspace, *(task.workspace for task in suite.tasks.values())]
    known = {_source_and_ref(folder)[0] for folder in declared if folder is not None}
    if source not in known:
        there = (
            ", ".join(sorted(_as_written_in_tasks(suite, folder) for folder in known)) or "none"
        )
        raise ProposalRefusedError(
            f"No task of the eval uses the workspace {workspace!r}, and eval.toml does not name "
            f"it either. A new task works on one of these, with or without @ref: {there}"
        )
    # git would read it as an option.
    if ref is not None and ref.startswith("-"):
        raise ProposalRefusedError(f"{ref!r} is not a git ref")
    # read_eval shows the resolved path, which would tie the task file to this machine.
    written = _as_written_in_tasks(suite, source)
    return written if ref is None else f"{written}@{ref}"


def _parsed(text: str, path: Path) -> TaskSpec:
    return _parse_task(tomllib.loads(text), path)


def _task_toml(name: str, prompt: str, workspace: str, *, has_hidden_tests: bool) -> str:
    if "\n" in prompt:
        # Over several lines, so that the person can read it.
        body = "\n".join(toml_string(line)[1:-1] for line in prompt.split("\n"))
        quoted_prompt = f'"""\n{body}"""'
    else:
        quoted_prompt = toml_string(prompt)
    lines = [
        f"name = {toml_string(name)}",
        f"prompt = {quoted_prompt}",
        f"workspace = {toml_string(workspace)}",
    ]
    if has_hidden_tests:
        lines.append(f"overlay = {toml_string(f'../hidden/{name}')}")
    return "\n".join(lines) + "\n"


def changes_of_new_task(
    suite: SuiteSpec, name: str, prompt: str, workspace: str, files: Sequence[HiddenTestFile]
) -> list[FileChange]:
    """The task's file, then its hidden tests."""
    try:
        _validate_name(name, "task")
    except ValueError as exc:
        raise ProposalRefusedError(f"{exc}. Use letters, digits, '.', '_' and '-'") from exc
    if name.startswith(".") or name.endswith("."):
        raise ProposalRefusedError("A task's name does not start or end with a dot")
    taken = why_taken(suite, name, has_hidden_tests=bool(files))
    if taken:
        raise ProposalRefusedError(taken)

    path = suite.root_dir / "tasks" / f"{name}.toml"
    workspace = _require_known_workspace(suite, workspace, path)
    text = _task_toml(name, prompt, workspace, has_hidden_tests=bool(files))
    try:
        text.encode("utf-8")
        task = _parsed(text, path)
    except ValueError as exc:
        raise ProposalRefusedError(f"The task would not load: {exc}") from exc
    # The overlay comes with the proposal, so it is not there to be looked for.
    errors = task_path_errors(suite.root_dir, replace(task, overlay=None), path)
    if errors:
        raise ProposalRefusedError(f"The task would not load: {'; '.join(errors)}")

    change = FileChange(path=shown_path(suite, path), base_text=None, new_text=text)
    overlay = _overlay_folder(suite, name)
    return [change, *(changes_in(suite, overlay, files) if files else [])]


def checked_patch(patch: str) -> str:
    if not patch.strip():
        raise ProposalRefusedError("The reference patch is empty")
    if len(patch) > _MAX_PATCH_CHARS:
        raise ProposalRefusedError(f"The reference patch is over {_MAX_PATCH_CHARS} characters")
    try:
        patch.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise ProposalRefusedError(f"The reference patch is not valid Unicode: {exc}") from exc
    # git calls a patch without it corrupt.
    return patch if patch.endswith("\n") else patch + "\n"


@contextmanager
def suite_with_task(
    suite: SuiteSpec, name: str, changes: Sequence[FileChange]
) -> Iterator[SuiteSpec]:
    """The eval with the proposed task, its hidden tests in a folder that lasts as long as
    the block runs. `changes` are those of `changes_of_new_task`."""
    path = suite.root_dir / "tasks" / f"{name}.toml"
    with tempfile.TemporaryDirectory(prefix="sift-overlay-", ignore_cleanup_errors=True) as made:
        folder = Path(made) / "overlay"
        for change in changes[1:]:
            relative = Path(change.path).relative_to(
                shown_path(suite, _overlay_folder(suite, name))
            )
            target = folder / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(change.new_text, encoding="utf-8", newline="\n")
        task = _parsed(changes[0].new_text, path)
        task = replace(task, overlay=folder if len(changes) > 1 else None)
        intent = read_intent(suite.root_dir)
        if intent:
            task = tasks_with_intent({name: task}, intent)[name]
        yield replace(suite, tasks={**suite.tasks, name: task})
