"""The folders a person told sift to serve every time: a JSON list of absolute paths.

`sift serve`, `sift folders` and `POST /api/folders` read and write it.
"""

from __future__ import annotations

import json
import os
import stat
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from sift_eval.store import atomic_write_text, file_lock, retry_while_in_use
from sift_eval.user_config import user_config_dir

_FILE_NAME = "folders.json"
_MAX_FILE_BYTES = 1024 * 1024
# A holder keeps the lock for one read and one write of a small file.
_LOCK_WAIT_SECS = 10.0

_warned: set[Path] = set()


class FolderError(ValueError):
    """A folder or a change of the list that is refused. `status` is the route's answer."""

    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code


def list_path() -> Path:
    try:
        return user_config_dir() / _FILE_NAME
    except RuntimeError as exc:
        raise FolderError(500, "no_home_folder", str(exc)) from exc


def same_folder(a: Path, b: Path) -> bool:
    """Also true for two spellings the file system takes as one: letter case on Windows
    and macOS, a link."""
    if os.path.normcase(a) == os.path.normcase(b):
        return True
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


def _read(path: Path) -> list[Path]:
    """Raises FolderError for a file that is there and is not the list."""
    try:
        info = path.stat()
        # Opening a FIFO blocks until something writes to it.
        if not stat.S_ISREG(info.st_mode) or info.st_size > _MAX_FILE_BYTES:
            raise ValueError("it is not a regular file of at most 1 MB")
        entries = json.loads(retry_while_in_use(path.read_bytes).decode("utf-8"))
        if not isinstance(entries, list) or not all(
            isinstance(entry, str) and Path(entry).is_absolute() for entry in entries
        ):
            raise ValueError("it is not a JSON list of absolute paths")
    except FileNotFoundError:
        return []
    except (OSError, ValueError, RecursionError) as exc:
        raise FolderError(500, "folders_unreadable", f"Cannot use {path}: {exc}") from exc
    return [Path(entry) for entry in entries]


def remembered_folders() -> list[Path]:
    """The list, or an empty one with a warning when it cannot be read."""
    try:
        path = list_path()
        return _read(path)
    except FolderError as exc:
        key = Path(str(exc))
        if key not in _warned:
            _warned.add(key)
            print(f"sift: {exc}. No folder is remembered", file=sys.stderr, flush=True)
        return []


@contextmanager
def _changing() -> Iterator[list[Path]]:
    """The list, written back when the block changes it. One process or thread at a time."""
    path = list_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with file_lock(path.with_name(f".{path.name}.lock"), wait_secs=_LOCK_WAIT_SECS):
            folders = _read(path)
            before = list(folders)
            yield folders
            if folders != before:
                text = json.dumps([str(folder) for folder in folders], indent=2)
                atomic_write_text(path, text + "\n")
    except BlockingIOError as exc:
        raise FolderError(
            409, "folders_busy", "Another sift process is changing the folders. Try again"
        ) from exc


def _has_eval_toml(folder: Path) -> bool:
    try:
        return (folder / "eval.toml").is_file()
    except OSError:
        return False


def checked_folder(raw: str) -> Path:
    """The folder `raw` names, resolved, if sift may remember it."""
    path = Path(os.path.expanduser(raw))
    if not path.is_absolute():
        raise FolderError(400, "invalid_path", "Give an absolute path, or one that starts with ~")
    try:
        folder = path.resolve(strict=True)
    except (FileNotFoundError, NotADirectoryError) as exc:
        raise FolderError(400, "folder_not_found", f"No folder at {path}") from exc
    except PermissionError as exc:
        raise FolderError(400, "folder_not_readable", f"Cannot open {path}") from exc
    # A NUL byte, a name too long, a loop of links.
    except (OSError, ValueError, RuntimeError) as exc:
        raise FolderError(400, "invalid_path", f"Not a usable path: {exc}") from exc
    try:
        with os.scandir(folder):
            pass
    except NotADirectoryError as exc:
        raise FolderError(400, "folder_not_found", f"{path} is not a folder") from exc
    except OSError as exc:
        raise FolderError(400, "folder_not_readable", f"Cannot list {folder}") from exc
    if _has_eval_toml(folder):
        raise FolderError(400, "inside_an_eval", f"{folder} is an eval. Give the folder it is in")
    for parent in folder.parents:
        if _has_eval_toml(parent):
            raise FolderError(400, "inside_an_eval", f"{folder} is inside the eval at {parent}")
    return folder


def remember(folder: Path) -> None:
    """Add a `checked_folder` to the list, once."""
    with _changing() as folders:
        if not any(same_folder(folder, known) for known in folders):
            folders.append(folder)


def forget(raw: str) -> Path:
    """Take the folder `raw` names off the list. It need not exist any more."""
    given = Path(os.path.abspath(os.path.expanduser(raw)))
    with _changing() as folders:
        for known in folders:
            if same_folder(known, given) or same_folder(known, given.resolve()):
                folders.remove(known)
                return known
    raise FolderError(404, "folder_not_remembered", f"Not a remembered folder: {given}")
