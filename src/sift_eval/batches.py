"""One JSON record for each batch: the name a person gave it, and under `run` what the
`sift run` call that made it has planned and started.

A record is `runs/<suite>/<batch_id>.batch.json`, beside the trials, so that a rename
never rewrites a trial. It is a file where `discover_runs` looks only for task folders.
`sift run` and `sift serve` are two processes that write it, so a change is made under a
lock, to what the file holds at that moment, and keys this version does not know are kept.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from sift_eval.store import (
    _validate_name,
    atomic_write_json,
    file_lock,
    is_drawn,
    retry_while_in_use,
    utc_now_iso,
)

MAX_NAME_CHARS = 80
_SUFFIX = ".batch.json"
# The lock is held to read and write one small file, so a longer wait means a stuck process.
_LOCK_WAIT_SECS = 10.0
# Progress is also written from the thread that is about to start a trial, and a write
# that is given up is made good by the next one.
_PROGRESS_LOCK_WAIT_SECS = 0.5
HEARTBEAT_SECS = 15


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


def _shown_name(record: dict[str, Any]) -> str | None:
    """The record's name, or None where there is none to show. A report must not fail over
    a label, and an agent can reach the file, so it is checked again on the way out."""
    name = record.get("name")
    try:
        return checked_name(name) if isinstance(name, str) else None
    except BatchNameRefusedError:
        return None


def _name_in(path: Path) -> str | None:
    try:
        return _shown_name(_read(path))
    except BatchRecordUnreadableError:
        return None


def record_paths(suite_root: Path) -> list[Path]:
    return list(suite_root.glob(f"*{_SUFFIX}"))


def read_records(suite_root: Path) -> list[tuple[str, str | None, dict[str, Any]]]:
    """Each record that can be read, as its batch id, the name to show and what it holds."""
    found = []
    for path in record_paths(suite_root):
        try:
            record = _read(path)
        except BatchRecordUnreadableError:
            continue
        found.append((path.name.removesuffix(_SUFFIX), _shown_name(record), record))
    return found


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
        for path in record_paths(suite_root)
        if (name := _name_in(path)) is not None
    }


def save_batch_name(suite_root: Path, batch_id: str, name: str | None) -> None:
    """Set the batch's name, or clear it with None. Of two writes the later one stands.

    `name` has been through `checked_name`.
    """

    def rename(record: dict[str, Any]) -> None:
        record.pop("name", None)
        if name is not None:
            record["name"] = name

    try:
        _update_record(suite_root, batch_id, rename, wait_secs=_LOCK_WAIT_SECS)
    except BlockingIOError:
        raise BatchRecordBusyError(
            "Another sift process is writing a batch record of this eval. Try again."
        ) from None


def _update_record(
    suite_root: Path,
    batch_id: str,
    change: Callable[[dict[str, Any]], None],
    *,
    wait_secs: float,
) -> None:
    path = _record_path(suite_root, batch_id)
    suite_root.mkdir(parents=True, exist_ok=True)
    with file_lock(suite_root / ".batches.lock", wait_secs=wait_secs):
        record = _read(path)
        record["batch_id"] = batch_id
        change(record)
        atomic_write_json(path, record)


class RunProgress:
    """The `run` key of a batch's record, for the length of one `sift run` call.

    A finished trial is not noted here: it is the one with a `run.json`. The whole key is
    kept in memory and written each time, so a write that failed is made good by the next.
    No failure to write ends the run; `warning` says that one happened.

    With nothing planned, no record is written.
    """

    def __init__(
        self,
        suite_root: Path,
        batch_id: str,
        *,
        planned: list[dict[str, Any]],
        jobs: int,
        grader: str | None,
        eval_hashes: dict[str, Any],
    ) -> None:
        self.warning: str | None = None
        self._suite_root = suite_root
        self._batch_id = batch_id
        self._run: dict[str, Any] = {
            "started_at": utc_now_iso(),
            "ended_at": None,
            "end": None,
            "jobs": jobs,
            "grader": grader,
            "eval": eval_hashes,
            "planned": planned,
            "started": {},
        }
        # Trials start in several threads, and the heartbeat has its own.
        self._lock = threading.Lock()
        self._ended = threading.Event()
        # A thread, because with one job the main thread is inside a trial until it ends.
        self._heartbeat = threading.Thread(target=self._beat, daemon=True)

    def __enter__(self) -> RunProgress:
        if self._run["planned"]:
            self._write()
            self._heartbeat.start()
        return self

    def __exit__(self, exc_type: type[BaseException] | None, *_: object) -> None:
        if not self._run["planned"]:
            return
        self._ended.set()
        self._heartbeat.join()
        with self._lock:
            self._run["ended_at"] = utc_now_iso()
            self._run["end"] = "finished" if exc_type is None else "interrupted"
        self._write(is_last=True)

    def trial_started(self, trial_id: str, task: str, config: str) -> None:
        with self._lock:
            self._run["started"][trial_id] = {
                "task": task,
                "config": config,
                "started_at": utc_now_iso(),
            }
        self._write()

    def _beat(self) -> None:
        while not self._ended.wait(HEARTBEAT_SECS):
            self._write()

    def _write(self, *, is_last: bool = False) -> None:
        # No later write makes up for the last one, so it waits as long as a rename does.
        wait_secs = _LOCK_WAIT_SECS if is_last else _PROGRESS_LOCK_WAIT_SECS
        with self._lock:
            self._run["heartbeat_at"] = utc_now_iso()
            try:
                _update_record(
                    self._suite_root,
                    self._batch_id,
                    lambda record: record.update(run=self._run),
                    wait_secs=wait_secs,
                )
            # A busy lock is a BlockingIOError, which is an OSError: it goes first.
            except BlockingIOError as exc:
                if is_last:
                    self._warn(exc)
            except (OSError, RecursionError, BatchRecordUnreadableError) as exc:
                self._warn(exc)

    def _warn(self, exc: Exception) -> None:
        self.warning = (
            "the progress of this run could not be saved in its batch record, so `sift "
            f"serve` may show it wrongly: {exc}"
        )
