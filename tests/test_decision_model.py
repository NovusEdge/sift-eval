import http.client
import json
import subprocess
import threading
import urllib.request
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


def test_ollama_question_types_and_metrics(tmp_path: Path):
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


def test_vertex_payload_and_safety_block(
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


def test_score_requires_two_criteria(tmp_path: Path):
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


def test_system_one_refusal_and_trace_summary(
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


def test_a_judge_asked_about_steps_is_not_called_without_a_whole_trace(
    tmp_path: Path, monkeypatch
):
    monkeypatch.setenv("SYS1_KEY", "secret-key")
    ctx = _ctx(tmp_path)

    def says_pass(_path, _headers, _body):
        return 200, {"answers": {"q1": {"type": "noul", "noul": 0.95, "confidence": 0.90}}}

    srv, received = _start_stub_server(says_pass)
    try:
        chk = CheckSpec(
            name="s1",
            type="decision_model",
            layer="outcome",
            config={
                "provider": "system_one",
                "endpoint": f"http://127.0.0.1:{srv.server_address[1]}/decide",
                "api_key_env": "SYS1_KEY",
                "model": "s1-judge",
                "state_fields": ["prompt", "trace_summary"],
                "questions": [{"key": "q1", "type": "boolean", "instructions": "Good?"}],
            },
        )

        no_trace = check_decision_model(chk, ctx).verdict
        # A runner killed at its timeout leaves a cut-off last line.
        (ctx.run_dir / "trace.jsonl").write_text(
            '{"type": "message", "role": "assistant", "content": "ok"}\n{"type": "tool_ca',
            encoding="utf-8",
        )
        cut_off_trace = check_decision_model(chk, ctx).verdict
        assert (no_trace, cut_off_trace, received) == ("error", "error", [])

        write_trace_jsonl(
            ctx.run_dir / "trace.jsonl",
            [{"type": "message", "role": "assistant", "content": "ok"}],
        )
        assert check_decision_model(chk, ctx).verdict == "pass"
    finally:
        srv.shutdown()
        srv.server_close()


def test_gcloud_token_is_fetched_once_for_several_checks(tmp_path: Path, monkeypatch):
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
    finally:
        clear_gcloud_token_cache()
        srv.shutdown()
        srv.server_close()


def test_multi_question_verdict_and_score(tmp_path: Path):
    scenarios = [
        ("uncertain_wins_over_pass", {"q1": {"type": "noul", "noul": 0.90}, "q2": {"type": "noul", "noul": 0.50}}, "uncertain", 0.5),
        ("fail_wins_over_uncertain", {"q1": {"type": "noul", "noul": 0.50}, "q2": {"type": "noul", "noul": 0.10}}, "fail", 0.0),
        ("fail_with_one_pass", {"q1": {"type": "noul", "noul": 0.95}, "q2": {"type": "noul", "noul": 0.05}}, "fail", 0.5),
        ("error_wins_over_fail", {"q1": {"type": "noul", "noul": 0.05}, "q2": {"type": "refusal"}}, "error", 0.0),
        ("error_with_one_pass", {"q1": {"type": "noul", "noul": 0.95}, "q2": {"type": "refusal"}}, "error", 0.5),
    ]
    current = {"answers": {}}

    def respond(_path, _headers, _body):
        return 200, {"answers": current["answers"]}

    srv, _ = _start_stub_server(respond)
    try:
        endpoint = f"http://127.0.0.1:{srv.server_address[1]}/v1/systemone"
        chk = CheckSpec(
            name="prec",
            type="decision_model",
            layer="outcome",
            config={
                "provider": "ollama",
                "endpoint": endpoint,
                "questions": [
                    {"key": "q1", "type": "boolean", "instructions": "Q1?"},
                    {"key": "q2", "type": "boolean", "instructions": "Q2?"},
                ],
            },
        )
        for label, ans, expected_verdict, expected_score in scenarios:
            current["answers"] = ans
            res = check_decision_model(chk, _ctx(tmp_path / label))
            assert res.verdict == expected_verdict, label
            assert res.score == expected_score, label
    finally:
        srv.shutdown()
        srv.server_close()


def test_http_failures_return_error(tmp_path: Path, monkeypatch):
    def respond(_path, _headers, _body):
        return 500, {"error": "internal error"}

    srv, _ = _start_stub_server(respond)
    try:
        endpoint = f"http://127.0.0.1:{srv.server_address[1]}/v1/systemone"
        chk = CheckSpec(
            name="err500",
            type="decision_model",
            layer="outcome",
            config={
                "provider": "ollama",
                "endpoint": endpoint,
                "questions": [{"key": "q1", "type": "boolean", "instructions": "Ok?"}],
            },
        )
        res_500 = check_decision_model(chk, _ctx(tmp_path / "h500"))
        assert res_500.verdict == "error"
    finally:
        srv.shutdown()
        srv.server_close()

    # Malformed URL -> ValueError caught -> verdict="error"
    chk_bad_url = CheckSpec(
        name="badurl",
        type="decision_model",
        layer="outcome",
        config={
            "provider": "ollama",
            "endpoint": "not-a-valid-url",
            "questions": [{"key": "q1", "type": "boolean", "instructions": "Ok?"}],
        },
    )
    res_bad_url = check_decision_model(chk_bad_url, _ctx(tmp_path / "badurl"))
    assert res_bad_url.verdict == "error"

    # http.client.HTTPException caught -> verdict="error"
    def raise_http_exc(*_args, **_kwargs):
        raise http.client.BadStatusLine("garbage")

    monkeypatch.setattr(urllib.request, "urlopen", raise_http_exc)
    chk_http_exc = CheckSpec(
        name="httpexc",
        type="decision_model",
        layer="outcome",
        config={
            "provider": "ollama",
            "endpoint": "http://127.0.0.1:9999/v1/systemone",
            "questions": [{"key": "q1", "type": "boolean", "instructions": "Ok?"}],
        },
    )
    res_http_exc = check_decision_model(chk_http_exc, _ctx(tmp_path / "httpexc"))
    assert res_http_exc.verdict == "error"


def test_missing_env_tokens_return_error(tmp_path: Path, monkeypatch):
    monkeypatch.delenv("MISSING_VERTEX_TOK", raising=False)
    monkeypatch.delenv("MISSING_SYS1_KEY", raising=False)

    chk_vertex = CheckSpec(
        name="v_missing_tok",
        type="decision_model",
        layer="outcome",
        config={
            "provider": "vertex",
            "project": "p1",
            "access_token_env": "MISSING_VERTEX_TOK",
            "questions": [{"key": "q1", "type": "boolean", "instructions": "Ok?"}],
        },
    )
    # The note must name the variable: a request sent without a token also ends in "error",
    # so the verdict alone would not show that the missing token was noticed.
    vertex = check_decision_model(chk_vertex, _ctx(tmp_path / "vt"))
    assert vertex.verdict == "error"
    assert "MISSING_VERTEX_TOK" in vertex.notes

    chk_sys1 = CheckSpec(
        name="s1_missing_key",
        type="decision_model",
        layer="outcome",
        config={
            "provider": "system_one",
            "endpoint": "http://127.0.0.1:1/decide",
            "api_key_env": "MISSING_SYS1_KEY",
            "model": "s1-judge",
            "questions": [{"key": "q1", "type": "boolean", "instructions": "Ok?"}],
        },
    )
    system_one = check_decision_model(chk_sys1, _ctx(tmp_path / "s1"))
    assert system_one.verdict == "error"
    assert "MISSING_SYS1_KEY" in system_one.notes


def test_vertex_locations(
    tmp_path: Path, monkeypatch
):
    monkeypatch.setenv("TEST_VERTEX_TOKEN", "tok-123")
    seen_urls: list[str] = []

    class FakeResp:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self):
            return json.dumps({"answers": {"q1": {"type": "noul", "noul": 0.9}}}).encode("utf-8")

    def fake_urlopen(req, timeout=None):
        seen_urls.append(req.full_url)
        return FakeResp()

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    expected_hosts = {
        "global": "aiplatform.googleapis.com",
        "us": "aiplatform.us.rep.googleapis.com",
        "eu": "aiplatform.eu.rep.googleapis.com",
    }
    for loc, host in expected_hosts.items():
        chk = CheckSpec(
            name=f"v_{loc}",
            type="decision_model",
            layer="outcome",
            config={
                "provider": "vertex",
                "project": "proj-x",
                "location": loc,
                "access_token_env": "TEST_VERTEX_TOKEN",
                "questions": [{"key": "q1", "type": "boolean", "instructions": "Ok?"}],
            },
        )
        res = check_decision_model(chk, _ctx(tmp_path / loc))
        assert res.verdict == "pass"
        assert seen_urls[-1] == f"https://{host}/v1beta1/projects/proj-x/locations/{loc}/decisions"

    chk_bad_loc = CheckSpec(
        name="v_bad_loc",
        type="decision_model",
        layer="outcome",
        config={
            "provider": "vertex",
            "project": "proj-x",
            "location": "asia-east1",
            "access_token_env": "TEST_VERTEX_TOKEN",
            "questions": [{"key": "q1", "type": "boolean", "instructions": "Ok?"}],
        },
    )
    res_bad = check_decision_model(chk_bad_loc, _ctx(tmp_path / "badloc"))
    assert res_bad.verdict == "error"


def test_gcloud_timeout_and_bad_confidence(
    tmp_path: Path, monkeypatch
):
    clear_gcloud_token_cache()

    def raise_timeout(*_args, **_kwargs):
        raise subprocess.TimeoutExpired(cmd=["gcloud", "auth", "print-access-token"], timeout=15)

    monkeypatch.setattr(subprocess, "run", raise_timeout)
    chk_timeout = CheckSpec(
        name="v_timeout",
        type="decision_model",
        layer="outcome",
        config={
            "provider": "vertex",
            "project": "p1",
            "questions": [{"key": "q1", "type": "boolean", "instructions": "Ok?"}],
        },
    )
    try:
        res_timeout = check_decision_model(chk_timeout, _ctx(tmp_path / "to"))
        assert res_timeout.verdict == "error"
    finally:
        clear_gcloud_token_cache()

    # Also test explicit "confidence": null on noul, non-numeric confidence, and non-numeric score probs
    payload_ref: dict = {}

    def respond(_path, _headers, _body):
        return 200, payload_ref["body"]

    srv, _ = _start_stub_server(respond)
    try:
        endpoint = f"http://127.0.0.1:{srv.server_address[1]}/v1/systemone"

        # 1) Explicit "confidence": null on noul -> falls back to max(p, 1.0 - p)
        payload_ref["body"] = {"answers": {"q1": {"type": "noul", "noul": 0.90, "confidence": None}}}
        chk_noul = CheckSpec(
            name="null_conf",
            type="decision_model",
            layer="outcome",
            config={
                "provider": "ollama",
                "endpoint": endpoint,
                "questions": [{"key": "q1", "type": "boolean", "instructions": "Ok?"}],
            },
        )
        res_null = check_decision_model(chk_noul, _ctx(tmp_path / "nullc"))
        assert res_null.verdict == "pass"
        assert res_null.details["questions"]["q1"]["confidence"] == 0.90

        # 2) Non-numeric confidence on noul -> verdict="error"
        payload_ref["body"] = {"answers": {"q1": {"type": "noul", "noul": 0.90, "confidence": "high"}}}
        res_bad_conf = check_decision_model(chk_noul, _ctx(tmp_path / "badc"))
        assert res_bad_conf.verdict == "error"

        # 3) Non-numeric score probability -> verdict="error"
        payload_ref["body"] = {
            "answers": {"s1": {"type": "score", "score": 2, "probabilities": {"0": "bad", "1": 0.9}}}
        }
        chk_score = CheckSpec(
            name="bad_score_probs",
            type="decision_model",
            layer="outcome",
            config={
                "provider": "ollama",
                "endpoint": endpoint,
                "questions": [
                    {
                        "key": "s1",
                        "type": "score",
                        "instructions": "Rate",
                        "criteria": ["low", "mid", "high"],
                    }
                ],
            },
        )
        res_bad_probs = check_decision_model(chk_score, _ctx(tmp_path / "badp"))
        assert res_bad_probs.verdict == "error"
    finally:
        srv.shutdown()
        srv.server_close()
