"""The `ui.json` documents sift's UI reads and writes. Their content is the UI's business."""

from __future__ import annotations

import hashlib
import json
import threading
from pathlib import Path
from typing import Any

from sift_eval.store import atomic_write_text

SETTINGS_FILE_NAME = "ui.json"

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


def encode_document(document: dict[str, Any]) -> bytes:
    """The document as it is stored and sent. Raises ValueError for one that cannot be."""
    try:
        # A browser's JSON.parse rejects NaN and Infinity, so they are never stored.
        text = json.dumps(
            document, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False
        )
    except RecursionError as exc:
        raise ValueError("the document is nested too deeply") from exc
    return (text + "\n").encode("utf-8")


def document_tag(payload: bytes) -> str:
    """The ETag of an encoded document, without the quotes HTTP puts around it."""
    return hashlib.sha256(payload).hexdigest()[:16]


def _read_unlocked(path: Path) -> bytes:
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return encode_document({})
    except OSError as exc:
        raise SettingsUnreadableError(f"Cannot read {path}: {exc}") from exc
    try:
        document = json.loads(raw.decode("utf-8"))
        if not isinstance(document, dict):
            raise ValueError("it holds no JSON object")
        return encode_document(document)
    except (ValueError, RecursionError) as exc:
        raise SettingsUnreadableError(f"Cannot use {path}: {exc}") from exc


def read_document(path: Path) -> bytes:
    """The encoded document in `path`, or the empty one when there is no file."""
    with _FILE_LOCK:
        return _read_unlocked(path)


def replace_document(path: Path, payload: bytes, expected_tag: str) -> None:
    """Replace `path` with `payload` if its document still has `expected_tag`."""
    with _FILE_LOCK:
        current_tag = document_tag(_read_unlocked(path))
        if current_tag != expected_tag:
            raise SettingsChangedError(current_tag)
        atomic_write_text(path, payload.decode("utf-8"))
