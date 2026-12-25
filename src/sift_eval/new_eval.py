"""Making an eval from a request: what is refused, and writing it whole or not at all."""

from __future__ import annotations

import os
import shutil
import tempfile
import threading
from collections.abc import Sequence
from pathlib import Path

from sift_eval.agent_runners import AGENTS
from sift_eval.eval_folders import creatable_folders, find_eval_folders
from sift_eval.store import _validate_name

TEMPLATES = ("coding-agent", "python-agent")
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


def create_eval(
    served_paths: Sequence[Path], *, folder: str, name: str, template: str, agent: str | None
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
        if template != "coding-agent":
            raise NewEvalError(400, "agent_not_allowed", "An agent needs the coding-agent template")
        if agent not in AGENTS:
            raise NewEvalError(400, "invalid_request", f"'agent' is one of: {', '.join(AGENTS)}")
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
