"""The files of each version of an eval, kept so that a saved trial can be graded under it again.

A version is what one grader grades a task with, named by the grader hash with
`version="any"`, as `hash_eval` puts it in a batch record. Under `.sift/versions/` in the eval
folder, `blobs/<sha256>` holds each distinct content once and `<version>.json` says which
contents the version's paths had. A version never changes after it is written.
"""

from __future__ import annotations

import hashlib
import tomllib
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path

from sift_eval.intent import INTENT_FILE
from sift_eval.models import GraderSpec, SuiteSpec, TaskSpec
from sift_eval.store import (
    _exec_command,
    _parse_grader,
    atomic_write_bytes,
    atomic_write_json,
    compute_grader_hash,
    utc_now_iso,
)


def versions_dir(suite: SuiteSpec) -> Path:
    return suite.root_dir / ".sift" / "versions"


def store_versions(suite: SuiteSpec, tasks: Sequence[TaskSpec], why: str) -> None:
    """Keep the version that each grader of the eval has now for each of `tasks`.

    A version that is stored already is left as it is, with the `why` it was first given.
    The first call for an eval also brings back older versions from its accepted proposals.
    """
    first_time = not versions_dir(suite).is_dir()
    made_at = utc_now_iso()
    for grader in suite.graders.values():
        if grader.source_path is None:
            continue
        _store(
            suite,
            grader.source_path,
            grader.source_path.read_bytes(),
            tasks,
            why=why,
            made_at=made_at,
            rebuilt=False,
        )
    # After the current ones, so that a version that is in use again is not marked rebuilt.
    if first_time:
        rebuild_from_proposals(suite)


def rebuild_from_proposals(suite: SuiteSpec) -> None:
    """Keep the grader files that accepted proposals replaced.

    Only the TOML is that old: the scripts and hidden tests are the ones there are now,
    which `rebuilt` says. `made_at` is when the proposal replaced the version.
    """
    # proposals.accept stores versions, so it imports this module.
    from sift_eval.proposals import list_proposals

    graders = {
        grader.source_path.relative_to(suite.root_dir).as_posix(): grader.source_path
        for grader in suite.graders.values()
        if grader.source_path is not None and suite.root_dir in grader.source_path.parents
    }
    proposals, _ = list_proposals(suite)
    for proposal in reversed(proposals):
        if proposal.state != "accepted":
            continue
        latest = proposal.revisions[-1]
        accepted_at = next(
            (entry.at for entry in reversed(proposal.thread) if entry.event == "accepted"),
            latest.created_at,
        )
        for change in latest.files:
            if change.path == INTENT_FILE or change.base_text is None:
                continue
            if change.path in graders:
                _store(
                    suite,
                    graders[change.path],
                    change.base_text.encode("utf-8"),
                    list(suite.tasks.values()),
                    why=latest.sentence or latest.title or latest.reason,
                    made_at=accepted_at,
                    rebuilt=True,
                )


def _store(
    suite: SuiteSpec,
    grader_path: Path,
    grader_text: bytes,
    tasks: Iterable[TaskSpec],
    *,
    why: str,
    made_at: str,
    rebuilt: bool,
) -> None:
    # Parsed from the bytes that are kept, so the hash is theirs even if the file changes.
    try:
        grader = _parse_grader(tomllib.loads(grader_text.decode("utf-8")), grader_path)
    except (ValueError, TypeError, AttributeError):
        # A grader that a proposal repaired can have been one that does not load.
        return
    for task in tasks:
        version, inputs = compute_grader_hash(grader, task=task, version="any")
        manifest = versions_dir(suite) / f"{version}.json"
        if manifest.is_file():
            continue
        contents = {grader_path: grader_text, **_files_read(grader, task)}
        # The blobs first: a manifest that is there names only blobs that are there.
        atomic_write_json(
            manifest,
            {
                "files": _store_blobs(suite, contents),
                "grader": grader.name,
                # Not a file, but in the hash: an exec check is given the whole task.
                "task": inputs.get("task", {}),
                "made_at": made_at,
                "why": why,
                "rebuilt": rebuilt,
            },
        )


def _files_read(grader: GraderSpec, task: TaskSpec) -> dict[Path, bytes]:
    """The check scripts and hidden tests, as `compute_grader_hash` picks them."""
    paths = []
    for check in grader.checks:
        command = _exec_command(check)
        if command and Path(command[0]).is_file():
            paths.append(Path(command[0]))
    if task.overlay is not None and task.overlay.is_dir():
        paths.extend(path for path in sorted(task.overlay.rglob("*")) if path.is_file())
    return {path: path.read_bytes() for path in paths}


def _store_blobs(suite: SuiteSpec, contents: Mapping[Path, bytes]) -> dict[str, str]:
    """Path to blob sha. A path in the eval folder is relative to it."""
    shas = {}
    for path, content in contents.items():
        sha = hashlib.sha256(content).hexdigest()
        blob = versions_dir(suite) / "blobs" / sha
        if not blob.is_file():
            atomic_write_bytes(blob, content)
        inside = suite.root_dir in path.parents
        shas[(path.relative_to(suite.root_dir) if inside else path).as_posix()] = sha
    return shas
