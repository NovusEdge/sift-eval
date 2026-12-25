from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import pytest
from pydantic import TypeAdapter
from small_eval import make_eval
from test_serve import _request, _running_server

from sift_eval import api_models as models
from sift_eval import batches
from sift_eval.batches import save_batch_name
from sift_eval.models import TrialContext
from sift_eval.runner import run_suite
from sift_eval.store import atomic_write_json

LONG_AGO = "2020-01-01T00:00:00Z"


def _record(root: Path) -> dict[str, Any]:
    [path] = (root / "runs" / "orders").glob("*.batch.json")
    return json.loads(path.read_text(encoding="utf-8"))


def _listed(addr: tuple[str, int]) -> list[dict[str, Any]]:
    status, _, raw = _request(addr, "/api/evals/orders/batches/progress")
    assert status == 200
    answer = json.loads(raw)
    TypeAdapter(models.BatchProgressList).validate_python(answer, strict=True)
    return answer["batches"]


def test_a_run_is_followed_from_its_plan_to_its_end(tmp_path: Path) -> None:
    root = make_eval(tmp_path / "orders")
    seen: list[tuple[dict[str, Any], dict[str, Any], str]] = []

    with _running_server(root) as addr:

        def target(task: dict[str, Any], ctx: TrialContext) -> str:
            seen.append((_record(root)["run"], _listed(addr)[0], ctx.trial_id))
            return "ok"

        summary = run_suite(root, target=target, n=2)
        [after] = _listed(addr)

    planned = [{"task": "t1", "config": "default", "trials": 2}]
    for done, (run, listed, trial_id) in enumerate(seen):
        assert run["planned"] == planned
        assert run["end"] is None
        assert run["started"][trial_id]["task"] == "t1"
        assert (listed["state"], listed["cells"]) == ("running", planned)
        assert (listed["planned"], listed["started"], listed["finished"]) == (2, done + 1, done)
        assert [trial["trial_id"] for trial in listed["in_flight"]] == [trial_id]
    run = _record(root)["run"]
    assert (run["end"], run["planned"], len(run["started"])) == ("finished", planned, 2)
    assert run["ended_at"] is not None
    assert (after["batch_id"], after["state"]) == (summary.batch_id, "finished")
    assert (after["finished"], after["cells"], after["in_flight"]) == (2, [], [])
    assert not summary.warnings


def test_a_run_that_leaves_by_an_exception_is_recorded_as_interrupted(tmp_path: Path) -> None:
    root = make_eval(tmp_path / "orders")

    def stop(*_: object) -> None:
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        run_suite(root, target=lambda task, ctx: "ok", on_progress=stop)
    assert _record(root)["run"]["end"] == "interrupted"
    with _running_server(root) as addr:
        assert _listed(addr)[0]["state"] == "stopped"


def test_a_rename_during_a_run_and_the_progress_keep_each_other(tmp_path: Path) -> None:
    root = make_eval(tmp_path / "orders")

    def target(task: dict[str, Any], ctx: TrialContext) -> str:
        save_batch_name(root / "runs" / "orders", _record(root)["batch_id"], "mid run")
        assert len(_record(root)["run"]["started"]) == 1
        return "ok"

    run_suite(root, target=target)
    record = _record(root)
    assert (record["name"], record["run"]["end"]) == ("mid run", "finished")


def test_the_heartbeat_goes_on_while_a_trial_blocks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(batches, "HEARTBEAT_SECS", 0.05)
    root = make_eval(tmp_path / "orders")
    beats: list[str] = []

    def target(task: dict[str, Any], ctx: TrialContext) -> str:
        record = _record(root)
        record["run"]["heartbeat_at"] = LONG_AGO
        atomic_write_json(root / "runs" / "orders" / f"{record['batch_id']}.batch.json", record)
        give_up_at = time.monotonic() + 5
        while time.monotonic() < give_up_at and _record(root)["run"]["heartbeat_at"] == LONG_AGO:
            time.sleep(0.01)
        beats.append(_record(root)["run"]["heartbeat_at"])
        return "ok"

    run_suite(root, target=target)
    assert beats[0] != LONG_AGO


def test_a_record_that_cannot_be_written_does_not_fail_the_run(tmp_path: Path) -> None:
    root = make_eval(tmp_path / "orders")

    def target(task: dict[str, Any], ctx: TrialContext) -> str:
        [path] = (root / "runs" / "orders").glob("*.batch.json")
        path.write_text("{not json", encoding="utf-8")
        return "ok"

    summary = run_suite(root, target=target)
    assert summary.ok == 1
    assert len([w for w in summary.warnings if "batch record" in w]) == 1


def _run(**changed: Any) -> dict[str, Any]:
    return {
        "started_at": LONG_AGO,
        "heartbeat_at": LONG_AGO,
        "ended_at": None,
        "end": None,
        "jobs": 1,
        "grader": None,
        "planned": [{"task": "t1", "config": "default", "trials": 1}],
        "started": {},
        **changed,
    }


def test_the_route_tells_a_silent_run_from_a_live_one_and_skips_what_it_cannot_read(
    tmp_path: Path,
) -> None:
    root = make_eval(tmp_path / "orders")
    suite_root = root / "runs" / "orders"
    suite_root.mkdir(parents=True)
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    records = {
        "silent": _run(),
        "live": _run(started_at=now, heartbeat_at=now),
        "no-time": _run(heartbeat_at="yesterday"),
        "other-end": _run(end="paused"),
        "wrong-shape": _run(planned=3),
        "not-an-object": [],
    }
    for batch_id, run in records.items():
        atomic_write_json(suite_root / f"{batch_id}.batch.json", {"run": run})
    (suite_root / "not-json.batch.json").write_text("{", encoding="utf-8")
    save_batch_name(suite_root, "only-named", "n")

    with _running_server(root) as addr:
        listed = _listed(addr)
    assert [(b["batch_id"], b["state"]) for b in listed] == [
        ("live", "running"),
        ("silent", "stopped"),
    ]
