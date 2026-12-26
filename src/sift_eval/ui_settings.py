"""The `ui.json` documents sift's UI reads and writes. Their content is the UI's business."""

from __future__ import annotations

import hashlib
import json
import stat
import threading
from pathlib import Path
from typing import Any

from sift_eval.store import atomic_write_text

SETTINGS_FILE_NAME = "ui.json"

_MAX_DEPTH = 64
_MAX_FILE_BYTES = 1024 * 1024
# Half the file limit: on Windows the file gets CRLF line ends, and a file sift wrote
# must stay readable.
_MAX_ENCODED_BYTES = _MAX_FILE_BYTES // 2

# Reads take it too: Windows refuses to replace a file that another thread has open.
# ponytail: guards one process only. Two `sift serve` processes writing one file can lose
# a write; a lock file beside it would close that.
_FILE_LOCK = threading.Lock()


class SettingsUnreadableError(Exception):
    """A file is there and is not a JSON object. It is left as it is."""


class SettingsChangedError(Exception):
    """The document is no longer the one the writer read."""

    def __init__(self, current_tag: str) -> None:
        super().__init__("The settings changed since they were read. Read them again")
        self.current_tag = current_tag


def _is_nested_too_deeply(document: dict[str, Any]) -> bool:
    level: list[Any] = [document]
    for _ in range(_MAX_DEPTH):
        level = [
            child
            for value in level
            if isinstance(value, dict | list)
            for child in (value.values() if isinstance(value, dict) else value)
        ]
    return any(isinstance(value, dict | list) for value in level)


def encode_document(document: dict[str, Any]) -> bytes:
    """The document as it is stored and sent. Raises ValueError for one that cannot be."""
    # Indented output grows with depth times lines: 64 KB of brackets once took 5.8 GB.
    if _is_nested_too_deeply(document):
        raise ValueError(f"the document is nested more than {_MAX_DEPTH} levels deep")
    # A browser's JSON.parse rejects NaN and Infinity, so they are never stored.
    text = json.dumps(document, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False)
    payload = (text + "\n").encode("utf-8")
    if len(payload) > _MAX_ENCODED_BYTES:
        raise ValueError("the document is over 512 KB once indented")
    return payload


def document_tag(payload: bytes) -> str:
    """The ETag of an encoded document, without the quotes HTTP puts around it."""
    return hashlib.sha256(payload).hexdigest()[:16]


def _read_unlocked(path: Path, missing: bytes | None) -> bytes:
    try:
        info = path.stat()
        # Opening a FIFO blocks until something writes to it, with the lock held.
        if not stat.S_ISREG(info.st_mode):
            raise SettingsUnreadableError(f"Cannot use {path}: it is not a regular file")
        if info.st_size > _MAX_FILE_BYTES:
            raise SettingsUnreadableError(f"Cannot use {path}: it is over 1 MB")
        raw = path.read_bytes()
    except FileNotFoundError:
        return encode_document({}) if missing is None else missing
    except OSError as exc:
        raise SettingsUnreadableError(f"Cannot read {path}: {exc}") from exc
    try:
        document = json.loads(raw.decode("utf-8"))
        if not isinstance(document, dict):
            raise ValueError("it holds no JSON object")
        return encode_document(document)
    except (ValueError, RecursionError) as exc:
        raise SettingsUnreadableError(f"Cannot use {path}: {exc}") from exc


def read_document(path: Path, missing: bytes | None = None) -> bytes:
    """The encoded document in `path`. With no file, `missing`, or else the empty object."""
    with _FILE_LOCK:
        return _read_unlocked(path, missing)


def replace_document(
    path: Path, payload: bytes, expected_tag: str, missing: bytes | None = None
) -> None:
    """Replace `path` with `payload` if its document still has `expected_tag`.

    `missing` must be what the writer's `read_document` was given.
    """
    with _FILE_LOCK:
        current_tag = document_tag(_read_unlocked(path, missing))
        if current_tag != expected_tag:
            raise SettingsChangedError(current_tag)
        atomic_write_text(path, payload.decode("utf-8"))
