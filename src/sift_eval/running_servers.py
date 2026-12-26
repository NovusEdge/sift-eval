"""The folders that running `sift serve` processes serve, one small file for each server.

`sift mcp` and `sift wait` read them: an eval a person only named on the command line of
`sift serve` is in no list of theirs.
"""

from __future__ import annotations

import os
import secrets
import threading
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path

from platformdirs import user_cache_path

from sift_eval.store import atomic_write_json, load_json

_REFRESH_SECS = 15
# A server that was killed leaves its file, which counts until it is this old.
_RUNNING_SECS = 3 * _REFRESH_SECS


def _servers_folder() -> Path:
    return user_cache_path("sift", appauthor=False) / "servers"


@contextmanager
def announced(served_paths: Callable[[], Sequence[Path]]) -> Iterator[None]:
    """Keep this server's folders on record for as long as the block runs. A cache folder
    that cannot be written must not keep the server from serving."""
    record = _servers_folder() / f"{secrets.token_hex(8)}.json"
    stopped = threading.Event()

    def write() -> None:
        try:
            record.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_json(record, {"paths": [str(path) for path in served_paths()]})
        except OSError:
            pass

    def keep_fresh() -> None:
        while not stopped.wait(_REFRESH_SECS):
            write()

    write()
    refreshing = threading.Thread(target=keep_fresh, daemon=True)
    refreshing.start()
    try:
        yield
    finally:
        stopped.set()
        refreshing.join()
        try:
            record.unlink(missing_ok=True)
        except OSError:
            pass


def served_now() -> list[Path]:
    """What the running servers serve, each folder once, in an order that does not change
    from one call to the next."""
    found: set[Path] = set()
    for record in _servers_folder().glob("*.json"):
        try:
            if time.time() - record.stat().st_mtime > _RUNNING_SECS:
                record.unlink()
                continue
            found.update(Path(path) for path in load_json(record)["paths"])
        except (OSError, ValueError, KeyError, TypeError):
            # Removed since it was listed, or damaged.
            continue
    return sorted((path for path in found if os.path.isdir(path)), key=str)
