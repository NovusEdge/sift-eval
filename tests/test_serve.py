from __future__ import annotations

import http.client
import json
import math
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest

from sift_eval.models import (
    SCHEMA_VERSION,
    CheckResult,
    GradeRecord,
    GraderSpec,
    RunRecord,
)
from sift_eval.serve import create_server
from sift_eval.store import (
    atomic_write_json,
    compute_grader_hash,
    load_suite,
    run_dir_for,
    write_grade,
    write_trace_jsonl,
)


@contextmanager
def _running_server(suite_dir: Path, *, grader: str | None = None) -> Iterator[tuple[str, int]]:
    server = create_server(suite_dir, host="127.0.0.1", port=0, grader=grader)
    host, port = server.server_address[:2]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield str(host), int(port)
    finally:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()


def _request(
    addr: tuple[str, int],
    path: str,
    *,
    method: str = "GET",
    body: bytes | dict[str, Any] | None = None,
    host: str | None = None,
    origin: str | None = None,
) -> tuple[int, dict[str, str], bytes]:
    """Send one request. A write carries the server's own page as its Origin unless given one."""
    data: bytes | None = None
    headers: dict[str, str] = {}
    if host is not None:
        headers["Host"] = host
    if origin is None and method != "GET":
        origin = f"http://{addr[0]}:{addr[1]}"
    if origin:
        headers["Origin"] = origin
    if isinstance(body, dict):
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    elif isinstance(body, bytes):
        data = body
        headers["Content-Type"] = "application/json"
    conn = http.client.HTTPConnection(addr[0], addr[1], timeout=5)
    try:
        conn.request(method, path, body=data, headers=headers)
        resp = conn.getresponse()
        return resp.status, dict(resp.getheaders()), resp.read()
    finally:
        conn.close()


def _seed_trial(
    runs_dir: Path,
    suite_name: str,
    task: str,
    config: str,
    config_slug: str,
    trial_id: str,
    *,
    status: str = "ok",
    verdict: str | None = "pass",
    cost_usd: float = 0.01,
    duration_ms: int = 120,
    started_at: str = "2026-12-21T00:00:00Z",
    diff_text: str = "",
    output_text: str = "done\n",
    stderr_text: str = "",
    trace_events: list[dict[str, Any]] | None = None,
    checks: list[CheckResult] | None = None,
    batch_id: str | None = None,
    experiment: str | None = None,
) -> Path:
    trial_dir = run_dir_for(runs_dir, suite_name, task, config_slug, trial_id)
    trial_dir.mkdir(parents=True, exist_ok=True)
    run = RunRecord(
        schema_version=SCHEMA_VERSION,
        suite=suite_name,
        task=task,
        config=config,
        config_slug=config_slug,
        model="gpt-test",
        trial_id=trial_id,
        started_at=started_at,
        finished_at=started_at,
        duration_ms=duration_ms,
        status=status,
        exit_code=0 if status == "ok" else 1,
        timed_out=False,
        error=None if status == "ok" else "boom",
        usage={"input_tokens": 100, "output_tokens": 50, "cost_usd": cost_usd},
        workspace=None,
        task_snapshot={"name": task, "prompt": f"Solve {task}"},
        config_snapshot={"name": config},
        batch_id=batch_id,
        experiment=experiment,
    )
    atomic_write_json(trial_dir / "run.json", run.to_dict())
    (trial_dir / "output.txt").write_text(output_text, encoding="utf-8")
    if diff_text:
        (trial_dir / "diff.patch").write_text(diff_text, encoding="utf-8")
    if stderr_text:
        (trial_dir / "stderr.txt").write_text(stderr_text, encoding="utf-8")
    if trace_events is not None:
        write_trace_jsonl(trial_dir / "trace.jsonl", trace_events)
    if verdict is not None:
        grader_spec = GraderSpec(name="default")
        digest, _ = compute_grader_hash(grader_spec)
        chk_list = checks or [
            CheckResult(name="c1", type="output", layer="outcome", verdict=verdict, score=1.0)
        ]
        grade = GradeRecord(
            schema_version=SCHEMA_VERSION,
            grader="default",
            grader_hash=digest,
            hash_inputs={},
            verdict=verdict,
            graded_at="2026-12-21T00:00:05Z",
            run_status=status,
            checks=chk_list,
        )
        write_grade(trial_dir, grader_spec, grade)
    return trial_dir


def _make_suite(tmp_path: Path) -> Path:
    sdir = tmp_path / "suite"
    (sdir / "tasks").mkdir(parents=True)
    (sdir / "configs").mkdir()
    (sdir / "graders").mkdir()
    (sdir / "eval.toml").write_text('name = "demo_suite"\n', encoding="utf-8")
    (sdir / "tasks" / "t1.toml").write_text('name = "t1"\nprompt = "p1"\n', encoding="utf-8")
    (sdir / "tasks" / "t2.toml").write_text('name = "t2"\nprompt = "p2"\n', encoding="utf-8")
    (sdir / "configs" / "base.toml").write_text('name = "base"\n', encoding="utf-8")
    (sdir / "configs" / "cand.toml").write_text('name = "cand"\n', encoding="utf-8")
    (sdir / "graders" / "default.toml").write_text('name = "default"\n', encoding="utf-8")

    suite = load_suite(sdir)
    _seed_trial(
        suite.runs_dir,
        "demo_suite",
        "t1",
        "base",
        "base",
        "20261221T000001Z-aaa111",
        verdict="pass",
        cost_usd=0.02,
        duration_ms=100,
        started_at="2026-12-21T00:00:01Z",
    )
    _seed_trial(
        suite.runs_dir,
        "demo_suite",
        "t2",
        "base",
        "base",
        "20261221T000002Z-bbb222",
        verdict="uncertain",
        cost_usd=0.04,
        duration_ms=200,
        started_at="2026-12-21T00:00:02Z",
        diff_text="diff --git a/a.py b/a.py\n@@ -1 +1 @@\n-old\n+new\n",
        output_text="candidate answer\n",
        stderr_text="minor warning\n",
        trace_events=[
            {"type": "message", "role": "assistant", "content": "Thinking", "turn": 1},
            {"type": "tool_call", "id": "c1", "name": "read", "args": {"path": "a.py"}, "turn": 1},
            {"type": "tool_result", "id": "c1", "name": "read", "output": "old", "ms": 12, "turn": 1},
        ],
        checks=[
            CheckResult(
                name="judge",
                type="decision_model",
                layer="outcome",
                verdict="uncertain",
                score=0.5,
                notes="0/1 questions passed (uncertain)",
                details={
                    "questions": {
                        "correct": {
                            "key": "correct",
                            "verdict": "uncertain",
                            "probability": 0.55,
                            "confidence": 0.55,
                        }
                    }
                },
            )
        ],
    )
    _seed_trial(
        suite.runs_dir,
        "demo_suite",
        "t1",
        "cand",
        "cand@gpt-4o",
        "20261221T000003Z-ccc333",
        status="agent_error",
        verdict=None,
        cost_usd=0.01,
        duration_ms=300,
        started_at="2026-12-21T00:00:03Z",
    )
    return sdir


def test_index_returns_dashboard_html(tmp_path: Path) -> None:
    sdir = _make_suite(tmp_path)
    with _running_server(sdir) as base_url:
        status, headers, raw = _request(base_url, "/")
        assert status == 200
        assert "text/html" in headers.get("Content-Type", "")
        text = raw.decode("utf-8")
        assert "demo_suite" in text
        # Self-contained: no external CDN links
        assert "https://" not in text
        assert "http://" not in text


def test_api_summary_returns_suite_metrics(tmp_path: Path) -> None:
    sdir = _make_suite(tmp_path)
    with _running_server(sdir) as base_url:
        status, _, raw = _request(base_url, "/api/summary")
        assert status == 200
        data = json.loads(raw.decode("utf-8"))
        assert data["suite"] == "demo_suite"
        assert data["grader"] == "default"
        assert data["tasks"] == ["t1", "t2"]
        assert "base" in data["configs"]
        assert "cand@gpt-4o" in data["configs"]

        base_cfg = data["configs"]["base"]
        assert math.isclose(base_cfg["suite_pass_rate"], 0.5)
        assert math.isclose(base_cfg["pooled_pass_rate"], 0.5)
        assert base_cfg["counts"]["pass"] == 1
        assert base_cfg["counts"]["uncertain"] == 1
        assert math.isclose(base_cfg["cpst_usd"], 0.06)
        assert len(data["uncertain_trials"]) == 1


def test_api_summary_and_trials_filter_by_batch_experiment_and_agent(tmp_path: Path) -> None:
    sdir = _make_suite(tmp_path)
    suite = load_suite(sdir)
    _seed_trial(
        suite.runs_dir, "demo_suite", "t1", "base", "base", "20261222T000001Z-ddd444",
        verdict="fail", batch_id="batch-1", experiment="exp",
    )
    # A different model gives the new trial an agent id of its own.
    run_json = (
        run_dir_for(suite.runs_dir, "demo_suite", "t1", "base", "20261222T000001Z-ddd444")
        / "run.json"
    )
    run = RunRecord.from_dict({**json.loads(run_json.read_text()), "model": "other-model"})
    atomic_write_json(run_json, run.to_dict())
    with _running_server(sdir) as base_url:
        for query in ("batch=batch-1", "experiment=exp", f"agent={run.agent_id}"):
            _, _, raw = _request(base_url, f"/api/summary?{query}")
            counts = json.loads(raw.decode("utf-8"))["configs"]["base"]["counts"]
            assert (counts["pass"], counts["fail"], counts["uncertain"]) == (0, 1, 0)

            _, _, raw = _request(base_url, f"/api/trials?{query}")
            assert [t["trial_id"] for t in json.loads(raw.decode("utf-8"))] == [
                "20261222T000001Z-ddd444"
            ]


def test_api_trials_filters_and_live_refresh(tmp_path: Path) -> None:
    sdir = _make_suite(tmp_path)
    suite = load_suite(sdir)
    with _running_server(sdir) as base_url:
        status, _, raw = _request(base_url, "/api/trials")
        assert status == 200
        all_trials = json.loads(raw.decode("utf-8"))
        assert len(all_trials) == 3
        required_keys = {
            "task",
            "config",
            "config_slug",
            "trial_id",
            "status",
            "verdict",
            "duration_ms",
            "cost_usd",
            "started_at",
            "human_annotations_count",
        }
        assert required_keys.issubset(all_trials[0].keys())

        # Filter by verdict=uncertain
        status, _, raw = _request(base_url, "/api/trials?verdict=uncertain")
        assert status == 200
        uncertain = json.loads(raw.decode("utf-8"))
        assert len(uncertain) == 1
        assert uncertain[0]["trial_id"] == "20261221T000002Z-bbb222"

        # Filter by verdict=ungraded
        status, _, raw = _request(base_url, "/api/trials?verdict=ungraded")
        assert status == 200
        ungraded = json.loads(raw.decode("utf-8"))
        assert len(ungraded) == 1
        assert ungraded[0]["config_slug"] == "cand@gpt-4o"

        # Filter by task=t1
        status, _, raw = _request(base_url, "/api/trials?task=t1")
        assert status == 200
        t1_trials = json.loads(raw.decode("utf-8"))
        assert len(t1_trials) == 2
        assert all(t["task"] == "t1" for t in t1_trials)

        # Filter by config=cand (matches cand@gpt-4o) and status=agent_error
        status, _, raw = _request(base_url, "/api/trials?config=cand&status=agent_error")
        assert status == 200
        cand_trials = json.loads(raw.decode("utf-8"))
        assert len(cand_trials) == 1
        assert cand_trials[0]["config_slug"] == "cand@gpt-4o"

        # Live refresh: seed a new trial on disk while server is running
        _seed_trial(
            suite.runs_dir,
            "demo_suite",
            "t2",
            "cand",
            "cand@gpt-4o",
            "20261221T000004Z-ddd444",
            verdict="fail",
            started_at="2026-12-21T00:00:04Z",
        )
        status, _, raw = _request(base_url, "/api/trials?verdict=fail")
        assert status == 200
        failed = json.loads(raw.decode("utf-8"))
        assert len(failed) == 1
        assert failed[0]["trial_id"] == "20261221T000004Z-ddd444"


def test_api_trial_detail(tmp_path: Path) -> None:
    sdir = _make_suite(tmp_path)
    with _running_server(sdir) as base_url:
        status, _, raw = _request(
            base_url, "/api/trial/t2/base/20261221T000002Z-bbb222"
        )
        assert status == 200
        detail = json.loads(raw.decode("utf-8"))
        assert detail["run"]["task"] == "t2"
        assert detail["run"]["trial_id"] == "20261221T000002Z-bbb222"
        assert detail["grade"]["verdict"] == "uncertain"
        assert detail["grade"]["checks"][0]["details"]["questions"]["correct"]["probability"] == 0.55
        assert "+new" in detail["diff"]
        assert detail["output"] == "candidate answer\n"
        assert detail["stderr"] == "minor warning\n"
        assert len(detail["trace"]) == 3
        assert detail["human_annotations"] == {}

        # Also works for config_slug containing '@'
        status, _, raw = _request(
            base_url, "/api/trial/t1/cand%40gpt-4o/20261221T000003Z-ccc333"
        )
        assert status == 200
        cand_detail = json.loads(raw.decode("utf-8"))
        assert cand_detail["run"]["config_slug"] == "cand@gpt-4o"
        assert cand_detail["grade"] is None


def test_a_request_addressed_to_another_host_name_is_refused(tmp_path: Path) -> None:
    sdir = _make_suite(tmp_path)

    with _running_server(sdir) as addr:
        # What a page on evil.example sends once that name is pointed at 127.0.0.1.
        status, _, raw = _request(addr, "/api/trials", host=f"evil.example:{addr[1]}")
        assert status == 403
        assert set(json.loads(raw)) == {"error"}
        # A proxy on this machine, such as a dev server, passes its own loopback name on.
        status, _, _ = _request(addr, "/api/trials", host="localhost:5173")
        assert status == 200


def test_a_review_posted_by_another_site_is_not_saved(tmp_path: Path) -> None:
    sdir = _make_suite(tmp_path)
    suite = load_suite(sdir)
    trial_id = "20261221T000002Z-bbb222"
    annotate_path = f"/api/trial/t2/base/{trial_id}/annotate"
    review = {"reviewer": "mallory", "verdict": "pass", "notes": ""}
    trial_dir = run_dir_for(suite.runs_dir, "demo_suite", "t2", "base", trial_id)
    saved_reviews = trial_dir / "grades" / "_human"

    with _running_server(sdir) as addr:
        for origin in ("http://evil.example", "null", ""):
            status, _, _ = _request(addr, annotate_path, method="POST", body=review, origin=origin)
            assert status == 403, origin
        assert not saved_reviews.exists()

        # The same page reached through a proxy on this machine: Origin and Host both name it.
        status, _, _ = _request(
            addr,
            annotate_path,
            method="POST",
            body=review,
            host="localhost:5173",
            origin="http://localhost:5173",
        )
        assert status == 200
        assert (saved_reviews / "mallory.json").is_file()


def test_api_annotate_atomic_write_and_validation(tmp_path: Path) -> None:
    sdir = _make_suite(tmp_path)
    suite = load_suite(sdir)
    trial_path = "/api/trial/t2/base/20261221T000002Z-bbb222"

    with _running_server(sdir) as base_url:
        # Valid annotation
        status, _, raw = _request(
            base_url,
            trial_path + "/annotate",
            method="POST",
            body={"reviewer": "alice", "verdict": "pass", "notes": "Looks good on review"},
        )
        assert status == 200
        saved = json.loads(raw.decode("utf-8"))
        assert saved["reviewer"] == "alice"
        assert saved["verdict"] == "pass"
        assert saved["notes"] == "Looks good on review"
        assert "annotated_at" in saved

        sidecar = (
            run_dir_for(suite.runs_dir, "demo_suite", "t2", "base", "20261221T000002Z-bbb222")
            / "grades"
            / "_human"
            / "alice.json"
        )
        assert sidecar.is_file()
        assert json.loads(sidecar.read_text(encoding="utf-8"))["verdict"] == "pass"

        # Shows up in subsequent GET /api/trial/... and GET /api/trials count
        status, _, raw = _request(base_url, trial_path)
        assert status == 200
        detail = json.loads(raw.decode("utf-8"))
        assert "alice" in detail["human_annotations"]
        assert detail["human_annotations"]["alice"]["notes"] == "Looks good on review"

        status, _, raw = _request(base_url, "/api/trials?verdict=uncertain")
        assert status == 200
        trials = json.loads(raw.decode("utf-8"))
        assert trials[0]["human_annotations_count"] == 1

        # Reject path-traversal reviewer names
        for bad_reviewer in ("../evil", "..", "a/b", "", "bad name"):
            status, _, _ = _request(
                base_url,
                trial_path + "/annotate",
                method="POST",
                body={"reviewer": bad_reviewer, "verdict": "pass", "notes": ""},
            )
            assert status == 400

        # Reject invalid verdicts
        for bad_verdict in ("error", "maybe", "", "PASS"):
            status, _, _ = _request(
                base_url,
                trial_path + "/annotate",
                method="POST",
                body={"reviewer": "bob", "verdict": bad_verdict, "notes": ""},
            )
            assert status == 400

        # Reject malformed JSON
        status, _, _ = _request(
            base_url,
            trial_path + "/annotate",
            method="POST",
            body=b"{not-valid-json",
        )
        assert status == 400

        # Reject oversized body (> 64KB) with 413
        big_payload = json.dumps(
            {"reviewer": "bob", "verdict": "pass", "notes": "x" * (65 * 1024)}
        ).encode("utf-8")
        status, _, _ = _request(
            base_url,
            trial_path + "/annotate",
            method="POST",
            body=big_payload,
        )
        assert status == 413


@pytest.mark.parametrize(
    ("path", "expected_status"),
    [
        ("/api/trial/t1/base/nonexistent-trial", 404),
        ("/api/trial/t1/base/..%2Fevil", 400),
        ("/api/trial/../base/tid", 400),
        ("/api/trial/..%2Fetc/base/tid", 400),
        ("/api/trial/t1/bad%24cfg/tid", 400),
        ("/api/trial/t1/cand%40..%2Fevil/tid", 400),
        ("/api/unknown", 404),
    ],
)
def test_invalid_and_unknown_paths(tmp_path: Path, path: str, expected_status: int) -> None:
    sdir = _make_suite(tmp_path)
    with _running_server(sdir) as base_url:
        status, _, raw = _request(base_url, path)
        assert status == expected_status
        body = json.loads(raw.decode("utf-8"))
        assert "error" in body
