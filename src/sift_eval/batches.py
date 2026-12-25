"""The names people give their batches, one JSON record each.

A record is `runs/<suite>/<batch_id>.batch.json`, beside the trials, so that a rename
never rewrites a trial. It is a file where `discover_runs` looks only for task folders.
`sift run` and `sift serve` are two processes that write it, so a change is made under a
lock, to what the file holds at that moment, and keys this version does not know are kept.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from sift_eval.store import (
    _validate_name,
    atomic_write_json,
    file_lock,
    is_drawn,
    retry_while_in_use,
)

MAX_NAME_CHARS = 80
_SUFFIX = ".batch.json"
# The lock is held to read and write one small file, so a longer wait means a stuck process.
_LOCK_WAIT_SECS = 10.0


class BatchNameRefusedError(ValueError):
    """The text cannot be a batch's name."""


class BatchRecordBusyError(Exception):
    """Another process held the records for too long."""


class BatchRecordUnreadableError(Exception):
    """A record does not hold a JSON object, so writing it would lose what it does hold."""


def checked_name(text: str) -> str | None:
    """`text` trimmed, or None when nothing is left, which stands for no name."""
    name = text.strip()
    if not name:
        return None
    if len(name) > MAX_NAME_CHARS:
        raise BatchNameRefusedError(f"A batch name has at most {MAX_NAME_CHARS} characters")
    # Also refuses line breaks, tabs, bidi overrides and lone surrogates.
    if not all(map(is_drawn, name)):
        raise BatchNameRefusedError(
            "A batch name is one line without control or invisible characters"
        )
    return name


def _record_path(suite_root: Path, batch_id: str) -> Path:
    return suite_root / f"{_validate_name(batch_id, 'batch')}{_SUFFIX}"


def _read(path: Path) -> dict[str, Any]:
    try:
        record = json.loads(retry_while_in_use(path.read_bytes))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, RecursionError) as exc:
        raise BatchRecordUnreadableError(f"{path}: {exc}") from exc
    if not isinstance(record, dict):
        raise BatchRecordUnreadableError(f"{path}: not a JSON object")
    return record


def _name_in(path: Path) -> str | None:
    """The record's name, or None where there is none to show. A report must not fail over
    a label, and an agent can reach the file, so it is checked again on the way out."""
    try:
        name = _read(path).get("name")
        return checked_name(name) if isinstance(name, str) else None
    except (BatchRecordUnreadableError, BatchNameRefusedError):
        return None


def batch_name(suite_root: Path, batch_id: str | None) -> str | None:
    if batch_id is None:
        return None
    try:
        return _name_in(_record_path(suite_root, batch_id))
    except ValueError:
        # An id no record can have, from a hand-written run.json.
        return None


def batch_names(suite_root: Path) -> dict[str, str]:
    """The name of each batch that has one, by batch id."""
    return {
        path.name.removesuffix(_SUFFIX): name
        for path in suite_root.glob(f"*{_SUFFIX}")
        if (name := _name_in(path)) is not None
    }


def save_batch_name(suite_root: Path, batch_id: str, name: str | None) -> None:
    """Set the batch's name, or clear it with None. Of two writes the later one stands.

    `name` has been through `checked_name`.
    """
    path = _record_path(suite_root, batch_id)
    suite_root.mkdir(parents=True, exist_ok=True)
    try:
        with file_lock(suite_root / ".batches.lock", wait_secs=_LOCK_WAIT_SECS):
            record = _read(path)
            record["batch_id"] = batch_id
            record.pop("name", None)
            if name is not None:
                record["name"] = name
            atomic_write_json(path, record)
    except BlockingIOError:
        raise BatchRecordBusyError(
            "Another sift process is naming a batch of this eval. Try again."
        ) from None
