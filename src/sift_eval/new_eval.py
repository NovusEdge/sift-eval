"""Making an eval from a request: what is refused, and writing it whole or not at all."""

from __future__ import annotations

import os
import re
import shutil
import tempfile
import threading
from collections.abc import Sequence
from pathlib import Path

from sift_eval.agent_runners import AGENTS
from sift_eval.eval_folders import creatable_folders, find_eval_folders
from sift_eval.new_tasks import _source_and_ref
from sift_eval.store import _validate_name
from sift_eval.validate import _is_a_tree_in

TEMPLATES = ("coding-agent", "python-agent", "blank")
# Anything else is read as a folder, so git's other transports (ext::) never reach git.
_URL = re.compile(r"(?:https?|ssh|git|file)://\S+|[\w.-]+@[\w.-]+:\S+")
# Well under the 255 bytes a file system gives one name, and what a sidebar can show.
MAX_NAME_LENGTH = 64
# Windows opens a device for these, with any extension, so no folder can be named so.
_DEVICE_NAMES = frozenset(
    ["con", "prn", "aux", "nul", *(f"{port}{n}" for port in ("com", "lpt") for n in range(10))]
)
# One request at a time looks for the name and then takes it.
_CREATING = threading.Lock()


class NewEvalError(ValueError):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code


def _name_problem(name: str) -> str | None:
    """Why a new eval cannot have this name, whatever else exists."""
    if len(name) > MAX_NAME_LENGTH:
        return f"A name has at most {MAX_NAME_LENGTH} characters"
    # Before sift's own rule, which would give a trailing space another reason.
    if name.endswith((".", " ")):
        return "A name cannot end with a dot or a space"
    try:
        _validate_name(name, "eval")
    except ValueError:
        return "A name has letters, digits, '.', '_' and '-' only"
    if name.split(".", 1)[0].lower() in _DEVICE_NAMES:
        return f"{name!r} is a device name on Windows"
    return None


def _is_taken(served_paths: Sequence[Path], folder: Path, name: str) -> bool:
    """Whether an eval anywhere under the served paths, or anything in `folder`, has this
    name. Without case, as Windows and macOS compare file names."""
    wanted = name.casefold()
    evals = (entry.name for entry in find_eval_folders(served_paths))
    if any(other is not None and other.casefold() == wanted for other in evals):
        return True
    return any(child.name.casefold() == wanted for child in folder.iterdir())


def split_repository(raw: str) -> tuple[str, str | None, bool]:
    """The repository's source, its ref or None, and whether the source is a git URL."""
    if _URL.fullmatch(raw):
        at = raw.rfind("@")
        # An `@` before the path is the user's name.
        if at > max(raw.rfind("/"), raw.rfind(":")):
            return raw[:at], raw[at + 1 :], True
        return raw, None, True
    return (*_source_and_ref(os.path.expanduser(raw)), False)


def _refused(message: str) -> NewEvalError:
    return NewEvalError(400, "invalid_workspace", message)


def _checked_ref(repo: Path, ref: str | None) -> None:
    # git would read a leading dash as an option.
    if ref is not None and (ref.startswith("-") or not _is_a_tree_in(repo, ref)):
        raise _refused(f"{ref!r} is no ref in {repo}")


def _checked_folder(source: str, ref: str | None) -> str:
    """The eval.toml text for a local repository."""
    folder = Path(source)
    if not folder.is_absolute():
        raise _refused("Give the folder as an absolute path, or one starting with ~")
    if not folder.is_dir():
        raise _refused(f"{folder} is not a folder")
    _checked_ref(folder, ref)
    resolved = str(folder.resolve())
    return resolved if ref is None else f"{resolved}@{ref}"


def create_eval(
    served_paths: Sequence[Path],
    *,
    folder: str,
    name: str,
    template: str,
    agent: str | None,
    workspace: str | None = None,
    test_command: str | None = None,
) -> Path:
    """Make the eval and return its folder. `folder` must be one `creatable_folders` gives,
    as it gives it: the request names no other path."""
    # Imported here: the command line imports the server, so the other way round waits.
    from sift_eval.cli import init_eval

    offered = {str(path): path for path in creatable_folders(served_paths)}
    if folder not in offered:
        raise NewEvalError(400, "folder_not_offered", "The server does not offer this folder")
    if template not in TEMPLATES:
        raise NewEvalError(400, "invalid_request", f"'template' is one of: {', '.join(TEMPLATES)}")
    if agent is not None:
        if template not in ("coding-agent", "blank"):
            raise NewEvalError(
                400, "agent_not_allowed", "An agent needs the coding-agent or blank template"
            )
        if agent not in AGENTS:
            raise NewEvalError(400, "invalid_request", f"'agent' is one of: {', '.join(AGENTS)}")
    written_workspace = None
    if template == "blank":
        if agent is None:
            raise NewEvalError(400, "agent_required", "A blank eval needs an agent")
        test_command = (test_command or "").strip()
        if not test_command:
            raise NewEvalError(
                400,
                "test_command_required",
                "A blank eval needs the command that runs the repository's tests",
            )
        if not workspace:
            raise _refused("A blank eval needs a repository: a folder or a git URL")
        source, ref, is_url = split_repository(workspace)
        if is_url:
            raise _refused("A git URL is not taken yet")
        written_workspace = _checked_folder(source, ref)
    elif workspace is not None or test_command is not None:
        raise NewEvalError(
            400, "blank_only", "'workspace' and 'test_command' need the blank template"
        )
    problem = _name_problem(name)
    if problem is not None:
        raise NewEvalError(400, "invalid_name", problem)

    parent = offered[folder]
    target = parent / name
    exists = NewEvalError(409, "eval_exists", f"{name!r} is already used")
    try:
        with _CREATING:
            if _is_taken(served_paths, parent, name):
                raise exists
            # Written one level down, where the eval list does not look, and then moved.
            staging = Path(tempfile.mkdtemp(prefix=".sift-new-", dir=parent))
            try:
                init_eval(
                    staging / name,
                    template,
                    [agent] if agent else [],
                    eval_name=name,
                    say=lambda line: None,
                    workspace=written_workspace,
                    test_command=test_command,
                )
                # Asked again: POSIX would rename over an empty folder made meanwhile.
                if os.path.lexists(target):
                    raise exists
                os.rename(staging / name, target)
            finally:
                shutil.rmtree(staging, ignore_errors=True)
    except OSError as exc:
        # The exception's own text names the temporary folder, which the person never asked for.
        reason = exc.strerror or str(exc)
        raise NewEvalError(500, "create_failed", f"Cannot write in {folder}: {reason}") from exc
    return target
