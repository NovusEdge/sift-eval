"""The files of each version of an eval, kept so that a saved trial can be graded under it again.

A version is what one grader grades a task with, named by the grader hash with
`version="any"`, as `hash_eval` puts it in a batch record. Under `.sift/versions/` in the eval
folder, `blobs/<sha256>` holds each distinct content once and `<version>.json` says which
contents the version's paths had. A version never changes after it is written.

`log.jsonl` there says which version came into force when: a line for each change of a grader
and the tasks it changed for. A text taken back to an earlier one is a line, not a version.
"""

from __future__ import annotations

import hashlib
import json
import tomllib
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sift_eval.models import GraderSpec, SuiteSpec, TaskSpec
from sift_eval.store import (
    _exec_command,
    _parse_grader,
    atomic_write_bytes,
    atomic_write_json,
    atomic_write_text,
    compute_grader_hash,
    file_lock,
    load_json,
    parse_time,
)


def versions_dir(suite: SuiteSpec) -> Path:
    return suite.root_dir / ".sift" / "versions"


def read_log(suite: SuiteSpec) -> list[dict[str, Any]]:
    """The changes, oldest first: {made_at, why, grader, tasks, version, rebuilt}."""
    try:
        text = (versions_dir(suite) / "log.jsonl").read_text("utf-8")
    except FileNotFoundError:
        return []
    return [json.loads(line) for line in text.splitlines()]


class _Log:
    def __init__(self, suite: SuiteSpec) -> None:
        self._path = versions_dir(suite) / "log.jsonl"
        self._entries = read_log(suite)
        self._saved = len(self._entries)
        # By grader and task, the version of its last line.
        self._in_force = {
            (entry["grader"], task): entry["version"]
            for entry in self._entries
            for task in entry["tasks"]
        }

    def add(
        self,
        grader: str,
        versions: Mapping[str, str],
        *,
        why: str,
        made_at: str,
        rebuilt: bool,
        in_use: frozenset[str] = frozenset(),
        proposal_id: str | None = None,
    ) -> None:
        """A line for each version in `versions`, by task, that was not in force."""
        changed: dict[tuple[str, str], list[str]] = {}
        for task, version in versions.items():
            before = self._in_force.get((grader, task))
            if before != version:
                self._in_force[grader, task] = version
                # Nothing was logged before it, so no edit made it: the eval had it already.
                is_first = before is None and proposal_id is None
                changed.setdefault((version, "first version" if is_first else why), []).append(
                    task
                )
        self._entries += [
            {
                "made_at": made_at,
                "why": line_why,
                "grader": grader,
                "tasks": tasks,
                "version": version,
                "rebuilt": rebuilt and version not in in_use,
                "proposal_id": proposal_id,
            }
            for (version, line_why), tasks in changed.items()
        ]

    def save(self) -> None:
        # Whole, so that a reader, who takes no lock, sees no half of a line.
        if len(self._entries) > self._saved:
            lines = "".join(f"{json.dumps(entry, sort_keys=True)}\n" for entry in self._entries)
            atomic_write_text(self._path, lines)


def store_versions(
    suite: SuiteSpec, tasks: Sequence[TaskSpec], why: str, *, proposal_id: str | None = None
) -> None:
    """Keep the version that each grader of the eval has now for each of `tasks`, and log it
    where it is not the one that was in force. `proposal_id` names the accepted proposal
    that made the change.

    The first call for an eval also brings back older versions from its accepted proposals.
    """
    sift_dir = suite.root_dir / ".sift"
    sift_dir.mkdir(exist_ok=True)
    # Two batches can start at once, and each rewrites the log.
    with file_lock(sift_dir / "versions.lock"):
        log = _Log(suite)
        # Before the current ones: a proposal knows who made a version, and when.
        if not (versions_dir(suite) / "log.jsonl").is_file():
            manifests = list(versions_dir(suite).glob("*.json"))
            if manifests:
                _log_the_manifests(suite, log, manifests)
            else:
                _rebuild_from_proposals(suite, log)
        # To the microsecond, which tells apart the two changes an acceptance can log.
        made_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        for grader in suite.graders.values():
            if grader.source_path is None:
                continue
            versions = _store(
                suite,
                grader.source_path,
                grader.source_path.read_bytes(),
                tasks,
                label={"made_at": made_at, "why": why, "rebuilt": False},
            )
            log.add(
                grader.name,
                versions,
                why=why,
                made_at=made_at,
                rebuilt=False,
                proposal_id=proposal_id,
            )
        log.save()


def _log_the_manifests(suite: SuiteSpec, log: _Log, paths: Sequence[Path]) -> None:
    """For a store from before there was a log: a line for each version, oldest first. One
    whose scripts, hidden tests or task changed since cannot be completed, and is left out."""
    manifests = [{**load_json(path), "version": path.stem} for path in paths]
    for manifest in sorted(manifests, key=lambda saved: parse_time(saved["made_at"])):
        grader = suite.graders.get(manifest["grader"])
        if grader is None or grader.source_path is None:
            continue
        inside = suite.root_dir in grader.source_path.parents
        path = grader.source_path.relative_to(suite.root_dir) if inside else grader.source_path
        sha = manifest["files"].get(path.as_posix())
        if sha is None:
            continue
        label = {key: manifest[key] for key in ("made_at", "why", "rebuilt")}
        versions = _store(
            suite,
            grader.source_path,
            (versions_dir(suite) / "blobs" / sha).read_bytes(),
            list(suite.tasks.values()),
            label=label,
            only=manifest["version"],
        )
        log.add(grader.name, versions, **label)


def _rebuild_from_proposals(suite: SuiteSpec, log: _Log) -> None:
    """Keep the grader files that accepted proposals replaced and made, in that order.

    Each grader's first proposal gives the "first version", and each proposal the version it
    made. A replaced text that no proposal made was edited by hand. Only the TOML is that
    old: the scripts and hidden tests are the ones there are now, which `rebuilt` says of
    every version but those in use.
    """
    # proposals.accept stores versions, so it imports this module.
    from sift_eval.proposals import list_proposals

    graders = {
        grader.source_path.relative_to(suite.root_dir).as_posix(): grader
        for grader in suite.graders.values()
        if grader.source_path is not None and suite.root_dir in grader.source_path.parents
    }
    tasks = list(suite.tasks.values())
    in_use = frozenset(
        compute_grader_hash(grader, task=task, version="any")[0]
        for grader in suite.graders.values()
        for task in tasks
    )
    proposals, _ = list_proposals(suite)
    accepted = sorted(
        (
            (entry.at, proposal.id, proposal)
            for proposal in proposals
            if proposal.state == "accepted"
            for entry in proposal.thread
            if entry.event == "accepted"
        ),
        key=lambda item: item[:2],
    )
    seen: set[str] = set()
    for accepted_at, _, proposal in accepted:
        latest = proposal.revisions[-1]
        for change in latest.files:
            if change.path not in graders or change.base_text is None:
                continue
            grader = graders[change.path]
            if change.path in seen:
                replaced_why, replaced_at = "hand edit", latest.created_at
            else:
                replaced_why, replaced_at = "first version", proposal.created_at
                seen.add(change.path)
            why_made = latest.sentence or latest.title or latest.reason
            made = (
                (change.base_text, replaced_why, replaced_at, None),
                (change.new_text, why_made, accepted_at, proposal.id),
            )
            for text, why, made_at, proposal_id in made:
                versions = _store(
                    suite,
                    grader.source_path,
                    text.encode("utf-8"),
                    tasks,
                    label={"made_at": made_at, "why": why, "rebuilt": True},
                    in_use=in_use,
                )
                # A replaced text is mostly the one the last proposal made: no new line.
                log.add(
                    grader.name,
                    versions,
                    why=why,
                    made_at=made_at,
                    rebuilt=True,
                    in_use=in_use,
                    proposal_id=proposal_id,
                )


def _store(
    suite: SuiteSpec,
    grader_path: Path,
    grader_text: bytes,
    tasks: Sequence[TaskSpec],
    *,
    label: Mapping[str, Any],
    in_use: frozenset[str] = frozenset(),
    only: str | None = None,
) -> dict[str, str]:
    """Keep the version of this grader text for each task, or with `only` that one version,
    and return the versions by task."""
    # Parsed from the bytes that are kept, so the hash is theirs even if the file changes.
    try:
        grader = _parse_grader(tomllib.loads(grader_text.decode("utf-8")), grader_path)
    except (ValueError, TypeError, AttributeError):
        # A grader that a proposal repaired can have been one that does not load.
        return {}
    versions = {}
    for task in tasks:
        version, inputs = compute_grader_hash(grader, task=task, version="any")
        if only is not None and version != only:
            continue
        versions[task.name] = version
        manifest = versions_dir(suite) / f"{version}.json"
        kept = {**label, "rebuilt": label["rebuilt"] and version not in in_use}
        if manifest.is_file():
            saved = load_json(manifest)
            if "grader_sha" in saved:
                continue
            # Written by a sift that kept too little to grade with. Its label stays.
            kept = {key: saved[key] for key in kept}
        contents = {grader_path: grader_text, **_files_read(grader, task)}
        # The blobs first: a manifest that is there names only blobs that are there.
        atomic_write_json(
            manifest,
            {
                "files": _store_blobs(suite, contents),
                "grader": grader.name,
                # What each blob of `files` is, so that the version can be put together.
                "grader_sha": hashlib.sha256(grader_text).hexdigest(),
                "scripts": inputs["exec_scripts"],
                "overlay": inputs["overlay_files"],
                # Not a file, but in the hash: an exec check is given the whole task.
                "task": inputs.get("task", {}),
                **kept,
            },
        )
    return versions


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
