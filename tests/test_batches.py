from __future__ import annotations

import json
import threading
from pathlib import Path

import pytest
from small_eval import make_eval, save_trial
from test_serve import _request, _running_server

from sift_eval.batches import (
    MAX_NAME_CHARS,
    BatchNameRefusedError,
    BatchRecordUnreadableError,
    batch_name,
    batch_names,
    checked_name,
    save_batch_name,
)
from sift_eval.cli import main
from sift_eval.metrics import build_report, format_report_text
from sift_eval.saved_trials import list_trials
from sift_eval.store import atomic_write_json, load_suite

BATCH = "20261225T100000Z-abc123"


@pytest.mark.parametrize(
    "text",
    [
        "two\nlines",
        "a\ttab",
        "escape\x1b[31m",
        "right\u202eleft",
        "zero\u200bwidth",
        "filler\u3164",
        "half \ud83d",
        "x" * (MAX_NAME_CHARS + 1),
    ],
)
def test_a_name_that_would_not_read_as_one_line_is_refused(text: str) -> None:
    with pytest.raises(BatchNameRefusedError):
        checked_name(text)


def test_a_name_is_trimmed_and_nothing_left_means_no_name() -> None:
    assert checked_name("  nightly run, café  \n") == "nightly run, café"
    assert checked_name("x" * MAX_NAME_CHARS) == "x" * MAX_NAME_CHARS
    assert checked_name("   ") is None


def test_a_rename_and_a_clear_keep_what_else_the_record_holds(tmp_path: Path) -> None:
    record = tmp_path / f"{BATCH}.batch.json"
    atomic_write_json(record, {"batch_id": BATCH, "name": "old", "later": 7})
    save_batch_name(tmp_path, BATCH, "new")
    assert json.loads(record.read_text(encoding="utf-8"))["later"] == 7
    assert batch_names(tmp_path) == {BATCH: "new"}
    save_batch_name(tmp_path, BATCH, None)
    assert json.loads(record.read_text(encoding="utf-8")) == {"batch_id": BATCH, "later": 7}
    assert batch_names(tmp_path) == {}


def test_renames_that_meet_leave_one_whole_record(tmp_path: Path) -> None:
    names = [f"name {i}" for i in range(20)]
    threads = [
        threading.Thread(target=save_batch_name, args=(tmp_path, BATCH, name)) for name in names
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert batch_name(tmp_path, BATCH) in names
    # No temporary file of a losing write is left behind.
    assert {path.name for path in tmp_path.iterdir()} == {f"{BATCH}.batch.json", ".batches.lock"}


def test_a_broken_record_is_shown_as_no_name_and_never_written_over(tmp_path: Path) -> None:
    record = tmp_path / f"{BATCH}.batch.json"
    record.write_text("{not json", encoding="utf-8")
    assert batch_name(tmp_path, BATCH) is None
    with pytest.raises(BatchRecordUnreadableError):
        save_batch_name(tmp_path, BATCH, "new")
    assert record.read_text(encoding="utf-8") == "{not json"
    # A name planted by hand or by an agent is checked again when it is read.
    atomic_write_json(record, {"name": "two\nlines"})
    assert batch_names(tmp_path) == {}


def _eval_with_two_batches(folder: Path) -> Path:
    root = make_eval(folder)
    for trial_id, batch in (("20261225T100000Z-aaa111", BATCH), ("20261225T110000Z-bbb222", "b2")):
        trial_dir = save_trial(root, trial_id)
        run = json.loads((trial_dir / "run.json").read_text(encoding="utf-8"))
        run["batch_id"] = batch
        atomic_write_json(trial_dir / "run.json", run)
    return root


def test_reports_and_trial_lists_carry_a_name_only_where_there_is_one(tmp_path: Path) -> None:
    suite = load_suite(_eval_with_two_batches(tmp_path / "e"))
    plain = build_report(suite, "default")
    assert plain["batch_names"] == {}
    assert "Batch " not in format_report_text(plain)

    save_batch_name(suite.runs_dir / suite.name, BATCH, "before the fix")
    named = build_report(suite, "default")
    assert named["batch_names"] == {BATCH: "before the fix"}
    assert f"Batch {BATCH}: before the fix\n" in format_report_text(named)
    # The record is beside the trials and is not one of them.
    assert named["incomplete_dirs"] == 0
    assert [(t["batch_id"], t["batch_name"]) for t in list_trials(suite, "default")] == [
        ("b2", None),
        (BATCH, "before the fix"),
    ]
    assert build_report(suite, "default", batch="b2")["batch_names"] == {}


def test_sift_run_records_a_name_and_refuses_a_bad_one_before_any_trial(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "e"
    assert main(["init", str(root)]) == 0
    capsys.readouterr()
    assert main(["run", str(root), "--name", "two\nlines"]) != 0
    assert not list(root.glob("runs/*/*"))
    capsys.readouterr()

    assert main(["run", str(root), "--name", "  first try ", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["batch_name"] == "first try"
    suite = load_suite(root)
    assert batch_names(suite.runs_dir / suite.name) == {out["batch_id"]: "first try"}

    assert main(["inspect", out["trials"][0]["dir"]]) == 0
    assert "Batch name: first try" in capsys.readouterr().out

    # Nothing left to run: the call has no trial, so it leaves no record.
    assert main(["run", str(root), "-n", "1", "--name", "empty", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["batch_name"] is None
    assert len(batch_names(suite.runs_dir / suite.name)) == 1


def test_the_route_sets_and_clears_a_name_and_refuses_the_rest(tmp_path: Path) -> None:
    root = _eval_with_two_batches(tmp_path / "e")
    suite_root = root / "runs" / "orders"
    path = f"/api/batches/{BATCH}/name"

    def put(addr: tuple[str, int], body: dict, **kwargs: str) -> tuple[int, str | None]:
        status, _, raw = _request(
            addr, kwargs.pop("path", path), method="PUT", body=body, **kwargs
        )
        return status, json.loads(raw).get("code")

    with _running_server(root) as addr:
        assert put(addr, {"name": " mine "}) == (200, None)
        assert batch_name(suite_root, BATCH) == "mine"
        assert put(addr, {"name": "a\nb"}) == (400, "invalid_batch_name")
        assert put(addr, {"name": 3}) == (400, "invalid_request")
        assert put(addr, {}) == (400, "invalid_request")
        gone = "/api/batches/20200101T000000Z-000000/name"
        assert put(addr, {"name": "x"}, path=gone) == (404, "batch_not_found")
        outside = "/api/batches/..%2F..%2Fx/name"
        assert put(addr, {"name": "x"}, path=outside) == (400, "invalid_request")
        assert put(addr, {"name": "x"}, origin="http://evil.example") == (403, "foreign_origin")
        assert put(addr, {"name": "x"}, host="evil.example") == (403, "foreign_host")
        assert batch_name(suite_root, BATCH) == "mine"
        assert put(addr, {"name": ""}) == (200, None)
        assert batch_name(suite_root, BATCH) is None
    with _running_server(root, host="0.0.0.0") as addr:
        assert put(addr, {"name": "x"}) == (403, "remote_writes_off")
