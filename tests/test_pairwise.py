from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

from sift_eval.models import RunRecord
from sift_eval.pairwise import compare_configs, format_pairwise_text


def _start_stub_server(handler_fn):
    class _Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            status, resp = handler_fn(body)
            payload = json.dumps(resp).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, format, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), _Handler)
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    return server, f"http://127.0.0.1:{server.server_port}/v1/systemone"


def _make_suite(tmp_path: Path) -> Path:
    suite_dir = tmp_path / "suite"
    (suite_dir / "tasks").mkdir(parents=True)
    (suite_dir / "configs").mkdir(parents=True)
    (suite_dir / "graders").mkdir(parents=True)
    (suite_dir / "eval.toml").write_text(
        'name = "ab-suite"\ndefault_config = "cfg-a"\ndefault_grader = "default"\nruns_dir = "runs"\n'
    )
    (suite_dir / "tasks" / "t1.toml").write_text('name = "t1"\nprompt = "Fix add()"\n')
    (suite_dir / "tasks" / "t2.toml").write_text('name = "t2"\nprompt = "Fix sub()"\n')
    (suite_dir / "configs" / "cfg-a.toml").write_text('name = "cfg-a"\nrunner = "echo"\n')
    (suite_dir / "configs" / "cfg-b.toml").write_text('name = "cfg-b"\nrunner = "echo"\n')
    (suite_dir / "graders" / "default.toml").write_text('name = "default"\n')

    def _write_trial(task: str, cfg: str, tid: str, diff_text: str, out_text: str, status: str = "ok"):
        tdir = suite_dir / "runs" / "ab-suite" / task / cfg / tid
        tdir.mkdir(parents=True)
        (tdir / "diff.patch").write_text(diff_text)
        (tdir / "output.txt").write_text(out_text)
        rec = RunRecord(
            schema_version=1,
            suite="ab-suite",
            task=task,
            config=cfg,
            config_slug=cfg,
            model=None,
            trial_id=tid,
            status=status,  # type: ignore[arg-type]
            exit_code=0 if status == "ok" else 75,
            timed_out=False,
            duration_ms=100,
            started_at="2026-12-21T00:00:00Z",
            finished_at="2026-12-21T00:00:01Z",
            error=None,
            usage=None,
            workspace=None,
            task_snapshot={},
            config_snapshot={},
        )
        (tdir / "run.json").write_text(json.dumps(rec.to_dict()), encoding="utf-8")

    _write_trial("t1", "cfg-a", "001", "+return a + b\n", "GOOD_A")
    _write_trial("t1", "cfg-b", "001", "+return a * b\n", "BAD_B")
    # Infra error trial should be skipped
    _write_trial("t1", "cfg-b", "002", "", "", status="infra_error")

    _write_trial("t2", "cfg-a", "001", "+return a - b\n", "TIE_A")
    _write_trial("t2", "cfg-b", "001", "+return a - b\n", "TIE_B")
    return suite_dir


def test_pairwise_order_swapped_agreement_and_tie(tmp_path: Path):
    suite_dir = _make_suite(tmp_path)

    def _handler(body: dict[str, Any]):
        state = body["state"]
        # Candidate 1 section vs Candidate 2 section
        c1 = state.split("### Candidate 1", 1)[1].split("### Candidate 2", 1)[0]
        if "GOOD_A" in c1:
            choice = "first"
        elif "BAD_B" in c1:
            choice = "second"
        else:
            choice = "tie"
        return 200, {
            "answers": {
                "winner": {
                    "type": "choice",
                    "choice": choice,
                    "probabilities": {"first": 0.9 if choice == "first" else 0.05, "second": 0.9 if choice == "second" else 0.05, "tie": 0.9 if choice == "tie" else 0.05},
                }
            }
        }

    srv, url = _start_stub_server(_handler)
    try:
        report = compare_configs(
            suite_dir,
            config_a="cfg-a",
            config_b="cfg-b",
            judge_config={"provider": "ollama", "endpoint": url, "model": "stub"},
        )
    finally:
        srv.shutdown()

    assert report["summary"]["total_pairs"] == 2
    assert report["summary"]["wins_a"] == 1
    assert report["summary"]["wins_b"] == 0
    assert report["summary"]["ties"] == 1
    assert report["summary"]["position_bias"] == 0
    assert report["summary"]["win_rate_a"] == 0.75
    text = format_pairwise_text(report)
    assert "cfg-a (A) vs cfg-b (B)" in text
    assert "[a] t1" in text and "[tie] t2" in text


def test_pairwise_detects_position_bias_and_errors(tmp_path: Path):
    suite_dir = _make_suite(tmp_path)

    # Always picks "first" regardless of swap -> pure position bias!
    def _biased_handler(_body: dict[str, Any]):
        return 200, {
            "answers": {
                "winner": {
                    "type": "choice",
                    "choice": "first",
                    "probabilities": {"first": 0.95, "second": 0.03, "tie": 0.02},
                }
            }
        }

    srv, url = _start_stub_server(_biased_handler)
    try:
        report = compare_configs(
            suite_dir,
            config_a="cfg-a",
            config_b="cfg-b",
            tasks=["t1"],
            judge_config={"provider": "ollama", "endpoint": url, "model": "stub"},
        )
    finally:
        srv.shutdown()

    assert report["summary"]["total_pairs"] == 1
    assert report["summary"]["uncertain"] == 1
    assert report["summary"]["position_bias"] == 1
    assert report["summary"]["win_rate_a"] is None
    assert report["pairs"][0]["verdict"] == "uncertain"
    assert report["pairs"][0]["position_bias"] is True

    # Safety block -> error verdict
    def _blocked_handler(_body: dict[str, Any]):
        return 200, {"prompt_feedback": {"block_reason": "SAFETY"}}

    srv2, url2 = _start_stub_server(_blocked_handler)
    try:
        report2 = compare_configs(
            suite_dir,
            config_a="cfg-a",
            config_b="cfg-b",
            tasks=["t1"],
            judge_config={"provider": "ollama", "endpoint": url2, "model": "stub"},
        )
    finally:
        srv2.shutdown()

    assert report2["summary"]["errors"] == 1
    assert report2["pairs"][0]["verdict"] == "error"
