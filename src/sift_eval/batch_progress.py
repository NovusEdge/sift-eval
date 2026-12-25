"""How far each batch's run has got, from its record and the trials on disk.

Apart from `batches`, which `sift run` imports, so that a run does not load pydantic.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ValidationError

from sift_eval.batches import HEARTBEAT_SECS, read_records
from sift_eval.store import parse_time, run_dir_for

# Three beats, so that one that comes late does not show a run as stopped.
_STALE_SECS = 3 * HEARTBEAT_SECS


class _Cell(BaseModel):
    task: str
    config: str
    trials: int


class _Start(BaseModel):
    task: str
    config: str
    started_at: str


class _Run(BaseModel):
    """`run` as a record holds it. Keys that a newer sift added are ignored."""

    started_at: str
    heartbeat_at: str
    ended_at: str | None
    end: Literal["finished", "interrupted"] | None
    jobs: int
    grader: str | None
    planned: list[_Cell]
    started: dict[str, _Start]


def _state(run: _Run) -> str:
    if run.end == "finished":
        return "finished"
    silent_for = datetime.now(timezone.utc) - parse_time(run.heartbeat_at)
    if run.end is None and silent_for.total_seconds() <= _STALE_SECS:
        return "running"
    return "stopped"


def _progress(runs_dir: Path, suite: str, run: _Run) -> dict[str, Any]:
    in_flight = [
        {"trial_id": trial_id, **start.model_dump()}
        for trial_id, start in run.started.items()
        # os.path, which answers False for a name no file can have instead of raising.
        if not os.path.isfile(
            run_dir_for(runs_dir, suite, start.task, start.config, trial_id) / "run.json"
        )
    ]
    state = _state(run)
    is_finished = state == "finished"
    return {
        **run.model_dump(include={"started_at", "heartbeat_at", "ended_at", "jobs", "grader"}),
        "state": state,
        "planned": sum(cell.trials for cell in run.planned),
        "started": len(run.started),
        "finished": len(run.started) - len(in_flight),
        "cells": [] if is_finished else [cell.model_dump() for cell in run.planned],
        "in_flight": [] if is_finished else in_flight,
    }


def running_batch_ids(runs_dir: Path, suite: str) -> frozenset[str]:
    """The batches `batch_progress` calls running, without looking for their trials."""
    found = set()
    for batch_id, _, record in read_records(runs_dir / suite):
        try:
            if _state(_Run.model_validate(record.get("run"))) == "running":
                found.add(batch_id)
        except (ValidationError, ValueError):
            continue
    return frozenset(found)


def batch_progress(runs_dir: Path, suite: str) -> list[dict[str, Any]]:
    """Every batch whose record has a `run` of the expected shape, newest first."""
    found = []
    for batch_id, name, record in read_records(runs_dir / suite):
        try:
            run = _Run.model_validate(record.get("run"))
            started = parse_time(run.started_at)
            entry = {"batch_id": batch_id, "name": name, **_progress(runs_dir, suite, run)}
        # An agent can reach the file, and an older or newer sift may have written it.
        except (ValidationError, ValueError):
            continue
        found.append((started, batch_id, entry))
    return [entry for *_, entry in sorted(found, key=lambda item: item[:2], reverse=True)]
