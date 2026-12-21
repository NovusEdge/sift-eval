import json
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from sift_eval.checkers import CheckContext
from sift_eval.checkers.decision_model import (
    check_decision_model,
    clear_gcloud_token_cache,
)
from sift_eval.models import SCHEMA_VERSION, CheckSpec, RunRecord, TaskSpec
from sift_eval.store import write_trace_jsonl


def _start_stub_server(handler_fn):
    received: list[dict] = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            received.append(
                {"path": self.path, "headers": dict(self.headers), "body": body}
            )
            status, resp = handler_fn(self.path, self.headers, body)
            raw = json.dumps(resp).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, format, *args):
            pass

    srv = HTTPServer(("127.0.0.1", 0), Handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, received


def _ctx(tmp_path: Path, *, diff_truncated: bool = False) -> CheckContext:
    run_dir = tmp_path / "run"
    art = tmp_path / "art"
    run_dir.mkdir(parents=True, exist_ok=True)
    art.mkdir(parents=True, exist_ok=True)
    (run_dir / "output.txt").write_text("Patched token expiry check.", encoding="utf-8")
    (run_dir / "diff.patch").write_text("+if expired: return False\n", encoding="utf-8")
    run = RunRecord(
        schema_version=SCHEMA_VERSION,
        suite="s",
        task="t",
        config="c",
        config_slug="c",
        model="m",
        trial_id="id1",
        started_at="2026-12-21T00:00:00Z",
        finished_at="2026-12-21T00:00:01Z",
        duration_ms=10,
        status="ok",
        exit_code=0,
        timed_out=False,
        error=None,
        usage=None,
        workspace={
            "source": "/tmp/x",
            "baseline_tree_sha": "abc",
            "changed_files": {"added": [], "modified": ["a.py"], "deleted": []},
            "has_diff": True,
            "diff_truncated": diff_truncated,
        },
        task_snapshot={},
        config_snapshot={},
    )
    return CheckContext(
        run_dir=run_dir,
        run=run,
        task=TaskSpec(name="t", prompt="Fix auth expiry"),
        grade_artifacts_dir=art,
    )


def test_decision_model_ollama_noul_choice_normalized_score_and_metrics(tmp_path: Path):
    def respond(_path, _headers, _body):
        return 200, {
            "answers": {
                "fixes_bug": {"type": "noul", "noul": 0.92, "confidence": 0.92},
                "verdict_cat": {
                    "type": "choice",
                    "choice": "good",
                    "probabilities": {"good": 0.88, "bad": 0.12},
                    "confidence": 0.88,
                },
                "quality": {
                    "type": "score",
                    "score": 1.80,  # 3 levels (0..2) -> normalized 0.90
                    "probabilities": {"0": 0.02, "1": 0.16, "2": 0.82},
                    "confidence": 0.82,
                },
            },
            "usage": {"input_tokens": 100, "output_tokens": 0},
        }

    srv, received = _start_stub_server(respond)
    try:
        endpoint = f"http://127.0.0.1:{srv.server_address[1]}/v1/systemone"
        chk = CheckSpec(
            name="dm",
            type="decision_model",
            layer="outcome",
            config={
                "provider": "ollama",
                "endpoint": endpoint,
                "model": "pplx-decider-flash",
                "state_fields": ["prompt", "diff", "output"],
                "questions": [
                    {"key": "fixes_bug", "type": "boolean", "instructions": "Fixes bug?"},
                    {
                        "key": "verdict_cat",
                        "type": "choice",
                        "instructions": "Quality?",
                        "criteria": {"good": "solid", "bad": "broken"},
                        "expected": ["good"],
                    },
                    {
                        "key": "quality",
                        "type": "score",
                        "instructions": "Rubric",
                        "criteria": ["none", "partial", "complete"],
                        "pass_above": 0.80,
                        "fail_below": 0.20,
                    },
                ],
            },
        )
        res = check_decision_model(chk, _ctx(tmp_path))
        assert res.verdict == "pass"
        # CheckResult.score is quality pass fraction (3/3 = 1.0), NOT min_confidence (0.82)
        assert res.score == 1.0
        assert res.metrics["min_confidence"] == 0.82
        assert "state" in received[0]["body"]
        assert (tmp_path / "art" / "dm.json").is_file()
    finally:
        srv.shutdown()
        srv.server_close()


def test_decision_model_vertex_payload_safety_block_uncertain_and_truncated_diff(
    tmp_path: Path, monkeypatch
):
    monkeypatch.setenv("TEST_VERTEX_TOKEN", "tok-123")

    def respond(_path, _headers, body):
        if "BLOCK_ME" in body.get("input", ""):
            return 200, {"prompt_feedback": {"block_reason": "safety"}, "answers": {}}
        return 200, {
            "answers": {
                "q1": {"type": "noul", "noul": 0.50, "confidence": 0.50},
            },
            "usage": {"total_input_tokens": 50, "total_output_tokens": 0},
        }

    srv, received = _start_stub_server(respond)
    try:
        endpoint = f"http://127.0.0.1:{srv.server_address[1]}/v1beta1/projects/p1/locations/global/decisions"
        chk = CheckSpec(
            name="vdm",
            type="decision_model",
            layer="outcome",
            config={
                "provider": "vertex",
                "endpoint": endpoint,
                "project": "p1",
                "access_token_env": "TEST_VERTEX_TOKEN",
                "model": "gemini-decision-2",
                "state_fields": ["prompt", "diff"],
                "questions": [
                    {"key": "q1", "type": "boolean", "instructions": "Clear fix?"},
                ],
            },
        )
        res_uncertain = check_decision_model(chk, _ctx(tmp_path / "u"))
        assert res_uncertain.verdict == "uncertain"
        assert received[0]["body"]["input"]
        assert received[0]["headers"]["X-Goog-User-Project"] == "p1"
        assert received[0]["headers"]["Authorization"] == "Bearer tok-123"

        # Truncated diff with "diff" in state_fields -> fail (not error)
        res_trunc = check_decision_model(chk, _ctx(tmp_path / "tr", diff_truncated=True))
        assert res_trunc.verdict == "fail"

        # Safety block -> error (fail closed)
        ctx_block = _ctx(tmp_path / "blk")
        ctx_block = CheckContext(
            run_dir=ctx_block.run_dir,
            run=ctx_block.run,
            task=TaskSpec(name="t", prompt="BLOCK_ME"),
            grade_artifacts_dir=ctx_block.grade_artifacts_dir,
        )
        res_block = check_decision_model(chk, ctx_block)
        assert res_block.verdict == "error"
    finally:
        srv.shutdown()
        srv.server_close()


def test_decision_model_score_requires_at_least_two_criteria(tmp_path: Path):
    chk = CheckSpec(
        name="bad_score",
        type="decision_model",
        layer="outcome",
        config={
            "provider": "ollama",
            "model": "pplx-decider-flash",
            "questions": [
                {"key": "q", "type": "score", "instructions": "x", "criteria": ["only_one"]}
            ],
        },
    )
    res = check_decision_model(chk, _ctx(tmp_path))
    assert res.verdict == "error"
    assert "at least 2" in res.notes


def test_decision_model_system_one_provider_refusal_and_trace_summary(
    tmp_path: Path, monkeypatch
):
    monkeypatch.setenv("SYS1_KEY", "secret-key")
    ctx = _ctx(tmp_path)
    write_trace_jsonl(
        ctx.run_dir / "trace.jsonl",
        [
            {"type": "tool_call", "id": "1", "name": "read", "args": {"path": "a.py"}, "turn": 1},
            {"type": "tool_result", "id": "1", "name": "read", "output": "ok", "is_error": False, "turn": 1},
            {"type": "message", "role": "assistant", "content": "Done.", "turn": 1},
        ],
    )
    ctx = CheckContext(
        run_dir=ctx.run_dir,
        run=ctx.run,
        task=TaskSpec(name="t", prompt="Fix auth expiry", expected={"status": "fixed"}),
        grade_artifacts_dir=ctx.grade_artifacts_dir,
    )

    def respond(_path, _headers, body):
        if "FAIL_NOW" in body.get("state", ""):
            return 200, {"answers": {"q1": {"type": "refusal", "reason": "unsafe"}}}
        return 200, {
            "answers": {"q1": {"type": "noul", "noul": 0.10, "confidence": 0.90}},
            "usage": {"input_tokens": 25, "cost": 0.001},
        }

    srv, received = _start_stub_server(respond)
    try:
        endpoint = f"http://127.0.0.1:{srv.server_address[1]}/decide"
        chk = CheckSpec(
            name="s1",
            type="decision_model",
            layer="outcome",
            config={
                "provider": "system_one",
                "endpoint": endpoint,
                "api_key_env": "SYS1_KEY",
                "model": "s1-judge",
                "state_fields": ["prompt", "trace_summary", "expected"],
                "questions": [{"key": "q1", "type": "boolean", "instructions": "Good?"}],
            },
        )
        res = check_decision_model(chk, ctx)
        assert res.verdict == "fail"
        assert res.score == 0.0
        assert res.metrics["judge_input_tokens"] == 25
        assert res.metrics["judge_cost_usd"] == 0.001
        assert received[0]["headers"]["Authorization"] == "Bearer secret-key"
        assert "### Trace Summary" in received[0]["body"]["state"]
        assert "### Expected" in received[0]["body"]["state"]

        # Refusal answer -> error
        ctx_refusal = CheckContext(
            run_dir=ctx.run_dir,
            run=ctx.run,
            task=TaskSpec(name="t", prompt="FAIL_NOW"),
            grade_artifacts_dir=ctx.grade_artifacts_dir,
        )
        res_ref = check_decision_model(chk, ctx_refusal)
        assert res_ref.verdict == "error"
    finally:
        srv.shutdown()
        srv.server_close()


def test_decision_model_vertex_gcloud_token_cache_and_clear(tmp_path: Path, monkeypatch):
    clear_gcloud_token_cache()
    calls = {"n": 0}

    def fake_run(*_args, **_kwargs):
        calls["n"] += 1
        return subprocess.CompletedProcess(
            args=["gcloud"], returncode=0, stdout=f"gcloud-tok-{calls['n']}\n", stderr=""
        )

    monkeypatch.setattr(subprocess, "run", fake_run)

    def respond(_path, _headers, _body):
        return 200, {"answers": {"q1": {"type": "noul", "noul": 0.95, "confidence": 0.95}}}

    srv, received = _start_stub_server(respond)
    try:
        endpoint = f"http://127.0.0.1:{srv.server_address[1]}/v1beta1/projects/p1/locations/global/decisions"
        chk = CheckSpec(
            name="vcache",
            type="decision_model",
            layer="outcome",
            config={
                "provider": "vertex",
                "endpoint": endpoint,
                "project": "p1",
                "questions": [{"key": "q1", "type": "boolean", "instructions": "Ok?"}],
            },
        )
        res1 = check_decision_model(chk, _ctx(tmp_path / "c1"))
        res2 = check_decision_model(chk, _ctx(tmp_path / "c2"))
        assert res1.verdict == "pass"
        assert res2.verdict == "pass"
        assert calls["n"] == 1
        assert received[0]["headers"]["Authorization"] == "Bearer gcloud-tok-1"
        assert received[1]["headers"]["Authorization"] == "Bearer gcloud-tok-1"

        clear_gcloud_token_cache()
        res3 = check_decision_model(chk, _ctx(tmp_path / "c3"))
        assert res3.verdict == "pass"
        assert calls["n"] == 2
        assert received[2]["headers"]["Authorization"] == "Bearer gcloud-tok-2"
    finally:
        clear_gcloud_token_cache()
        srv.shutdown()
        srv.server_close()
