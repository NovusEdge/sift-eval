from __future__ import annotations

import http.client
import json
import threading
import time
import urllib.parse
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
    trial_grades_lock,
    write_grade,
    write_trace_jsonl,
)


@contextmanager
def _running_server(
    *paths: Path,
    grader: str | None = None,
    host: str = "127.0.0.1",
    allow_remote_writes: bool = False,
) -> Iterator[tuple[str, int]]:
    server = create_server(
        paths, host=host, port=0, grader=grader, allow_remote_writes=allow_remote_writes
    )
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        # A server bound to every address is still reached over loopback here: Windows
        # refuses a connection to 0.0.0.0.
        yield "127.0.0.1", int(port)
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
    headers: dict[str, str] | None = None,
) -> tuple[int, dict[str, str], bytes]:
    """Send one request. A write carries the server's own page as its Origin unless given one."""
    data: bytes | None = None
    headers = dict(headers or {})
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
        (trial_dir / "diff.patch").write_bytes(diff_text.encode())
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


def _make_eval(folder: Path, name: str, trial_ids: list[str]) -> None:
    """An eval with one task, and one passing trial per id, started at the time in the id."""
    for part in ("tasks", "configs", "graders"):
        (folder / part).mkdir(parents=True)
    (folder / "eval.toml").write_text(f'name = "{name}"\n', encoding="utf-8")
    (folder / "tasks" / "t1.toml").write_text('name = "t1"\nprompt = "p1"\n', encoding="utf-8")
    (folder / "configs" / "base.toml").write_text('name = "base"\n', encoding="utf-8")
    (folder / "graders" / "default.toml").write_text('name = "default"\n', encoding="utf-8")
    runs_dir = load_suite(folder).runs_dir
    for trial_id in trial_ids:
        day, clock = trial_id[:8], trial_id[9:15]
        started_at = f"{day[:4]}-{day[4:6]}-{day[6:]}T{clock[:2]}:{clock[2:4]}:{clock[4:]}Z"
        _seed_trial(runs_dir, name, "t1", "base", "base", trial_id, started_at=started_at)


def _get_json(addr: tuple[str, int], path: str) -> tuple[int, Any]:
    status, _, raw = _request(addr, path)
    return status, json.loads(raw)


def test_a_folder_of_evals_is_listed_and_each_is_served_by_name(tmp_path: Path) -> None:
    # Folder names sort the other way round from the eval names: the list goes by name.
    _make_eval(tmp_path / "z", "alpha", ["20261221T000001Z-aaa111", "20261222T000001Z-aaa222"])
    _make_eval(tmp_path / "y", "beta", ["20261220T000001Z-bbb111"])
    (tmp_path / "z" / "tasks" / "t2.toml").write_text('name = "t2"\nprompt = "p"\n', "utf-8")
    # The trial found last on disk is not the one started last.
    alpha_runs = load_suite(tmp_path / "z").runs_dir
    _seed_trial(
        alpha_runs, "alpha", "t1", "base", "base", "zzz-old", started_at="2026-12-01T00:00:00Z"
    )
    # Without a name in eval.toml, the folder's name is the eval's.
    _make_eval(tmp_path / "unnamed", "unnamed", [])
    (tmp_path / "unnamed" / "eval.toml").write_text("", encoding="utf-8")

    with _running_server(tmp_path) as addr:
        _, listing = _get_json(addr, "/api/evals")
        listed = [
            (e["name"], e["task_count"], e["trial_count"], e["last_run_at"])
            for e in listing["evals"]
        ]
        assert listed == [
            ("alpha", 2, 3, "2026-12-22T00:00:01Z"),
            ("beta", 1, 1, "2026-12-20T00:00:01Z"),
            ("unnamed", 1, 0, None),
        ]

        _, beta = _get_json(addr, "/api/evals/beta/trials")
        assert [t["trial_id"] for t in beta["trials"]] == ["20261220T000001Z-bbb111"]
        _, summary = _get_json(addr, "/api/evals/alpha/summary")
        assert (summary["suite"], summary["configs"]["base"]["counts"]["pass"]) == ("alpha", 3)
        status, detail = _get_json(addr, "/api/evals/alpha/trial/t1/base/20261221T000001Z-aaa111")
        assert (status, detail["run"]["suite"]) == (200, "alpha")

        # Which eval a route without a name would mean is not defined here.
        for path in ("/api/trials", "/api/summary", "/"):
            assert _get_json(addr, path)[0] == 404, path


def test_the_eval_list_gives_each_configs_pass_rate_as_the_trials_stand_now(
    tmp_path: Path,
) -> None:
    _make_eval(tmp_path / "orders", "orders", ["20261221T000001Z-aaa111"])
    runs_dir = load_suite(tmp_path / "orders").runs_dir

    def pass_rates() -> dict[str, Any]:
        _, listing = _get_json(addr, "/api/evals")
        (entry,) = listing["evals"]
        assert entry["grader"] == "default"
        return entry["pass_rates"]

    with _running_server(tmp_path) as addr:
        assert pass_rates() == {
            "base": {"suite_pass_rate": 1.0, "pooled_pass_rate": 1.0, "graded": 1, "trials": 1}
        }

        # The figures are kept between requests, and must not outlive what they were read from.
        _seed_trial(runs_dir, "orders", "t1", "base", "base", "later-fail", verdict="fail")
        _seed_trial(runs_dir, "orders", "t1", "cand", "cand", "ungraded", verdict=None)
        assert pass_rates() == {
            "base": {"suite_pass_rate": 0.5, "pooled_pass_rate": 0.5, "graded": 2, "trials": 2},
            "cand": {"suite_pass_rate": None, "pooled_pass_rate": None, "graded": 0, "trials": 1},
        }

        # A regrade rewrites a grade in place: same trial folders, same file size.
        _seed_trial(
            runs_dir, "orders", "t1", "base", "base", "20261221T000001Z-aaa111", verdict="fail"
        )
        assert pass_rates()["base"]["pooled_pass_rate"] == 0.0


def test_the_eval_list_names_the_lead_and_the_task_that_fails_most(tmp_path: Path) -> None:
    folder = tmp_path / "shop-project" / "evals" / "shop"
    _make_eval(folder, "shop", [])
    runs_dir = load_suite(folder).runs_dir

    def seed(config: str, trial_id: str, task: str, verdict: str, batch: str) -> None:
        _seed_trial(
            runs_dir, "shop", task, config, config, trial_id, verdict=verdict, batch_id=batch,
            started_at=f"2026-12-{batch[-1].zfill(2)}T00:00:00Z",
        )

    # Two graded trials, both passed: too few to lead over a config with more.
    seed("lucky", "l1", "t1", "pass", "b1")
    seed("lucky", "l2", "t1", "pass", "b1")
    seed("steady", "s1", "t1", "pass", "b1")
    seed("steady", "s2", "hard", "fail", "b1")
    seed("steady", "s3", "t1", "pass", "b2")
    seed("steady", "s4", "t1", "pass", "b2")

    with _running_server(tmp_path / "shop-project" / "evals") as addr:

        def entry() -> dict[str, Any]:
            (listed,) = _get_json(addr, "/api/evals")[1]["evals"]
            return listed

        listed = entry()
        assert listed["project"] == "shop-project"
        lead = listed["lead"]
        assert (lead["config"], lead["graded"], lead["batch_pass_rates"]) == (
            "steady", 4, [0.5, 1.0],
        )
        assert listed["worst_task"] == {"task": "hard", "failed": 1, "graded": 1}
        assert listed["tasks_failing_every_time"] == 1
        assert lead["stale_trials"] == 0

        # A changed grader makes trials stale without touching a trial file.
        (folder / "graders" / "default.toml").write_text(
            'name = "default"\n[[checks]]\nname = "c"\ntype = "exec"\nlayer = "outcome"\n'
            'command = "true"\n',
            encoding="utf-8",
        )
        assert entry()["lead"]["stale_trials"] == 4


def test_several_paths_are_served_and_an_eval_reached_twice_is_one_eval(tmp_path: Path) -> None:
    _make_eval(tmp_path / "group" / "inner", "inner", [])
    _make_eval(tmp_path / "alone", "alone", [])
    (tmp_path / "group" / "link-to-inner").symlink_to(tmp_path / "group" / "inner")

    # A folder of evals, an eval, and that folder's eval again by its own path.
    with _running_server(tmp_path / "group", tmp_path / "alone", tmp_path / "group" / "inner") as addr:
        _, listing = _get_json(addr, "/api/evals")
        assert [(e["name"], e["error"]) for e in listing["evals"]] == [
            ("alone", None),
            ("inner", None),
        ]
        assert _get_json(addr, "/api/evals/inner/trials")[0] == 200
        assert _get_json(addr, "/api/trials")[0] == 404

    # The same eval given twice is still a server started on one eval.
    with _running_server(tmp_path / "alone", tmp_path / "alone") as addr:
        assert _get_json(addr, "/api/trials") == (200, [])


def test_the_lead_leaves_out_a_running_batch_until_it_ends(tmp_path: Path) -> None:
    _make_eval(tmp_path, "shop", [])
    runs_dir = load_suite(tmp_path).runs_dir

    def seed(trial_id: str, batch: str, verdict: str) -> None:
        _seed_trial(
            runs_dir, "shop", "t1", "base", "base", trial_id, verdict=verdict, batch_id=batch,
            started_at=f"2026-12-0{batch[-1]}T00:00:00Z",
        )

    def record(batch: str, end: str | None) -> None:
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        run = {
            "started_at": now, "heartbeat_at": now, "ended_at": end and now, "end": end,
            "jobs": 1, "grader": None, "planned": [], "started": {},
        }
        atomic_write_json(runs_dir / "shop" / f"{batch}.batch.json", {"run": run})

    for trial_id in ("a1", "a2", "a3"):
        seed(trial_id, "b1", "pass")
    record("b1", None)

    with _running_server(tmp_path) as addr:

        def lead() -> tuple[float, list[float]]:
            (listed,) = _get_json(addr, "/api/evals")[1]["evals"]
            return listed["lead"]["pass_rate"], listed["lead"]["batch_pass_rates"]

        # The only batch, though it runs: there is nothing else to show.
        assert lead() == (1.0, [1.0])

        record("b1", "finished")
        seed("b1", "b2", "fail")
        record("b2", None)
        assert lead() == (1.0, [1.0])

        # Ending changes no trial file, so the figures must not come from the cache.
        record("b2", "finished")
        assert lead() == (0.75, [1.0, 0.0])


def test_an_eval_added_while_the_server_runs_is_served(tmp_path: Path) -> None:
    with _running_server(tmp_path) as addr:
        assert _get_json(addr, "/api/evals")[1]["evals"] == []

        _make_eval(tmp_path / "late", "late", ["20261221T000001Z-aaa111"])

        _, listing = _get_json(addr, "/api/evals")
        assert [e["name"] for e in listing["evals"]] == ["late"]
        assert _get_json(addr, "/api/evals/late/trials")[0] == 200


def test_a_review_posted_to_a_named_eval_is_saved_in_that_eval(tmp_path: Path) -> None:
    trial_id = "20261221T000001Z-aaa111"
    _make_eval(tmp_path / "one", "alpha", [trial_id])
    _make_eval(tmp_path / "two", "beta", [trial_id])

    with _running_server(tmp_path) as addr:
        status, _, _ = _request(
            addr,
            f"/api/evals/beta/trial/t1/base/{trial_id}/annotate",
            method="POST",
            body={"reviewer": "alice", "verdict": "fail", "notes": ""},
        )

    assert status == 200
    saved = "runs/{name}/t1/base/" + trial_id + "/grades/_human/alice.json"
    assert (tmp_path / "two" / saved.format(name="beta")).is_file()
    assert not (tmp_path / "one" / saved.format(name="alpha")).exists()


def test_a_review_is_refused_while_the_trial_is_being_graded(tmp_path: Path) -> None:
    """A grading removes what appears under `grades` while a check's command runs, so a
    review saved then would be lost."""
    trial_id = "20261221T000001Z-aaa111"
    _make_eval(tmp_path, "alpha", [trial_id])
    trial_dir = run_dir_for(load_suite(tmp_path).runs_dir, "alpha", "t1", "base", trial_id)
    annotate_path = f"/api/evals/alpha/trial/t1/base/{trial_id}/annotate"
    review = {"reviewer": "alice", "verdict": "fail", "notes": ""}

    with _running_server(tmp_path) as addr:
        with trial_grades_lock(trial_dir):
            status, _, raw = _request(addr, annotate_path, method="POST", body=review)
            assert (status, json.loads(raw)["code"]) == (409, "trial_being_graded")
            assert not (trial_dir / "grades" / "_human").exists()
        status, _, _ = _request(addr, annotate_path, method="POST", body=review)
        assert status == 200
        assert (trial_dir / "grades" / "_human" / "alice.json").is_file()


def test_evals_that_cannot_be_served_are_listed_with_the_reason(tmp_path: Path) -> None:
    _make_eval(tmp_path / "good", "good", ["20261221T000001Z-aaa111"])
    _make_eval(tmp_path / "copy-a", "twin", [])
    _make_eval(tmp_path / "copy-b", "twin", [])
    (tmp_path / "broken").mkdir()
    (tmp_path / "broken" / "eval.toml").write_text("name = [unclosed\n", encoding="utf-8")
    # Valid TOML holding a value of the wrong type.
    _make_eval(tmp_path / "mistyped", "mistyped", [])
    (tmp_path / "mistyped" / "graders" / "default.toml").write_text(
        'name = "default"\nchecks = 5\n', encoding="utf-8"
    )
    # A folder the user may not enter. Root may enter any folder, so it shows nothing there.
    (tmp_path / "locked").mkdir()
    (tmp_path / "locked").chmod(0)

    try:
        with _running_server(tmp_path) as addr:
            status, listing = _get_json(addr, "/api/evals")
            assert status == 200
            by_folder = {Path(e["path"]).name: e for e in listing["evals"]}
            assert by_folder["good"]["error"] is None
            assert (by_folder["broken"]["name"], bool(by_folder["broken"]["error"])) == (None, True)
            assert by_folder["mistyped"]["error"]
            # Each twin names both folders, so the user can tell which to rename.
            for folder in ("copy-a", "copy-b"):
                assert str(tmp_path / "copy-a") in by_folder[folder]["error"]
                assert str(tmp_path / "copy-b") in by_folder[folder]["error"]

            assert _get_json(addr, "/api/evals/good/trials")[0] == 200
            for eval_name, expected in (
                ("twin", (409, "eval_name_shared")),
                ("nowhere", (404, "eval_not_found")),
                ("mistyped", (500, "eval_invalid")),
            ):
                status, body = _get_json(addr, f"/api/evals/{eval_name}/trials")
                assert (status, body["code"]) == expected
            # A route that does not exist is a 404 whatever state the eval is in.
            status, body = _get_json(addr, "/api/evals/mistyped/nothing")
            assert (status, body["code"]) == (404, "not_found")
            status, body = _get_json(addr, "/api/evals/good/trial/t1/base/no-such-trial")
            assert (status, body["code"]) == (404, "trial_not_found")
    finally:
        (tmp_path / "locked").chmod(0o700)


def test_a_request_can_pick_a_grader_the_eval_defines(tmp_path: Path) -> None:
    sdir = _make_suite(tmp_path)
    (sdir / "graders" / "strict.toml").write_text('name = "strict"\n', encoding="utf-8")

    graded_trial = "trial/t1/base/20261221T000001Z-aaa111"

    def verdicts(addr: tuple[str, int], query: str) -> set[str]:
        _, trials = _get_json(addr, f"/api/evals/demo_suite/trials{query}")
        return {t["verdict"] for t in trials["trials"]}

    with _running_server(sdir) as addr:
        # The seeded grades belong to the default grader, so under strict nothing is graded.
        assert verdicts(addr, "?grader=strict") == {"ungraded"}
        assert "pass" in verdicts(addr, "")
        _, summary = _get_json(addr, "/api/evals/demo_suite/summary?grader=strict")
        assert summary["grader"] == "strict"
        _, detail = _get_json(addr, f"/api/evals/demo_suite/{graded_trial}?grader=strict")
        assert detail["grade"] is None

        # The name becomes part of a path, so one the eval does not define is refused.
        for route in ("trials", "summary", graded_trial):
            for prefix in ("/api", "/api/evals/demo_suite"):
                for unknown in ("nope", "..%2F..%2Fdefault"):
                    status, body = _get_json(addr, f"{prefix}/{route}?grader={unknown}")
                    assert (status, body["code"]) == (400, "unknown_grader"), (prefix, route)

    # The server's own grader applies when a request names none, and gives way when one does.
    with _running_server(sdir, grader="strict") as addr:
        assert verdicts(addr, "") == {"ungraded"}
        assert "pass" in verdicts(addr, "?grader=default")


def test_definition_lists_tasks_and_each_graders_checks_in_run_order(tmp_path: Path) -> None:
    sdir = _make_suite(tmp_path)
    (sdir / "hidden").mkdir()
    (sdir / "tasks" / "t2.toml").write_text(
        'name = "t2"\nprompt = "p2"\ntags = ["slow"]\noverlay = "../hidden"\n', encoding="utf-8"
    )
    (sdir / "graders" / "default.toml").write_text(
        'name = "default"\n'
        '[outcomes."tests edited"]\nkind = "forbidden"\n'
        '[[checks]]\nname = "zz_first"\ntype = "diff_guard"\nrequired = true\n'
        'outcome = "tests edited"\n'
        '[[checks]]\nname = "aa_second"\ntype = "output"\ncontains = ["ok"]\n',
        encoding="utf-8",
    )

    with _running_server(sdir) as addr:
        _, without_intent = _get_json(addr, "/api/evals/demo_suite/definition")
        (sdir / "intent.md").write_text("Good.\n\n## t2\nFast too.\n", encoding="utf-8")
        _, definition = _get_json(addr, "/api/evals/demo_suite/definition")

    assert without_intent["intent"] == {"shared": "", "tasks": []}
    assert definition["intent"] == {"shared": "Good.", "tasks": [{"task": "t2", "text": "Fast too."}]}
    tasks = {task["name"]: task for task in definition["tasks"]}
    assert (tasks["t2"]["prompt"], tasks["t2"]["tags"]) == ("p2", ["slow"])
    assert (tasks["t1"]["has_hidden_tests"], tasks["t2"]["has_hidden_tests"]) == (False, True)
    (grader,) = definition["graders"]
    assert [(c["name"], c["type"], c["required"]) for c in grader["checks"]] == [
        ("zz_first", "diff_guard", True),
        ("aa_second", "output", False),
    ]
    # The outcomes a graded verdict lists, in its order: how the run stopped, then each
    # outcome as its first check runs.
    assert [(o["name"], o["kind"], o["checks"]) for o in grader["outcomes"]] == [
        ("stopped_normally", "wanted", []),
        ("tests edited", "forbidden", ["zz_first"]),
        ("aa_second", "wanted", ["aa_second"]),
    ]


def test_trials_and_summary_filter_by_start_time(tmp_path: Path) -> None:
    sdir = _make_suite(tmp_path)
    # The seeded trials started at 00:00:01, :02 and :03 on 2026-12-21.

    with _running_server(sdir) as addr:

        def started(query: str) -> list[str]:
            _, body = _get_json(addr, f"/api/evals/demo_suite/trials?{query}")
            return sorted(t["started_at"][-3:-1] for t in body["trials"])

        # since includes its own second, until leaves its own out.
        assert started("since=2026-12-21T00:00:02Z") == ["02", "03"]
        assert started("until=2026-12-21T00:00:02Z") == ["01"]
        assert started("since=2026-12-21T00:00:02Z&until=2026-12-21T00:00:03Z") == ["02"]
        # Milliseconds and another offset name the same moments.
        assert started("since=2026-12-21T00:00:02.500Z") == ["03"]
        assert started("since=2026-12-21T01:00:03%2B01:00") == ["03"]

        _, summary = _get_json(addr, "/api/evals/demo_suite/summary?since=2026-12-21T00:00:02Z")
        assert summary["configs"]["base"]["counts"]["pass"] == 0
        assert summary["configs"]["base"]["counts"]["uncertain"] == 1

        status, body = _get_json(addr, "/api/evals/demo_suite/trials?since=yesterday")
        assert (status, body["code"]) == (400, "invalid_request")

        # The undecided list counts the same trials as the list beside it.
        def undecided_trials(query: str) -> dict[str, int]:
            _, body = _get_json(addr, f"/api/evals/demo_suite/undecided/grades?{query}")
            return {task: entry["trials"] for task, entry in body["tasks"].items()}

        everything = undecided_trials("")
        assert sum(everything.values()) == 3
        assert sum(undecided_trials("since=2026-12-21T00:00:02Z").values()) == 2
        assert undecided_trials("since=2030-01-01T00:00:00Z") == {}
        status, body = _get_json(addr, "/api/evals/demo_suite/undecided?until=yesterday")
        assert (status, body["code"]) == (400, "invalid_request")


def test_a_config_is_served_alone_or_with_its_model_variants(tmp_path: Path) -> None:
    eval_dir = tmp_path / "orders"
    _make_eval(eval_dir, "orders", [])
    runs_dir = load_suite(eval_dir).runs_dir
    _seed_trial(runs_dir, "orders", "t1", "base", "base", "plain")
    _seed_trial(runs_dir, "orders", "t1", "base", "base@tiny", "with-model")

    with _running_server(eval_dir) as addr:

        def trial_ids(query: str) -> list[str]:
            _, body = _get_json(addr, f"/api/evals/orders/trials?{query}")
            return sorted(trial["trial_id"] for trial in body["trials"])

        assert trial_ids("config=base") == ["plain", "with-model"]
        assert trial_ids("config_slug=base") == ["plain"]
        assert trial_ids("config_slug=base@tiny") == ["with-model"]

        _, summary = _get_json(addr, "/api/evals/orders/summary?config_slug=base")
        assert list(summary["configs"]) == ["base"]
        _, undecided = _get_json(addr, "/api/evals/orders/undecided?config_slug=base")
        assert undecided["tasks"]["t1"]["trials"] == 1


def test_trials_name_the_gaps_in_each_record(tmp_path: Path) -> None:
    sdir = _make_suite(tmp_path)
    suite = load_suite(sdir)
    cut_off = _seed_trial(
        suite.runs_dir, "demo_suite", "t1", "base", "base", "20261222T000001Z-ddd444",
        trace_events=[],
    )
    run_json = cut_off / "run.json"
    run = json.loads(run_json.read_text(encoding="utf-8"))
    run["timed_out"] = True
    run["workspace"] = {"diff_truncated": True}
    atomic_write_json(run_json, run)

    with _running_server(sdir) as addr:
        _, body = _get_json(addr, "/api/evals/demo_suite/trials")

    gaps = {t["trial_id"]: t["record_gaps"] for t in body["trials"]}
    assert gaps["20261222T000001Z-ddd444"] == ["run stopped at its timeout", "diff truncated"]
    # Seeded with a trace, and with none.
    assert gaps["20261221T000002Z-bbb222"] == []
    assert gaps["20261221T000001Z-aaa111"] == ["no steps recorded"]


def _seed_behaving_trial(
    eval_dir: Path,
    trial_id: str,
    *,
    calls: list[tuple[str, dict[str, Any]]],
    files: list[str] | None = None,
    **seed_options: Any,
) -> None:
    """A trial of task t1 that made these tool calls and changed these files."""
    suite = load_suite(eval_dir)
    trace_events = [
        {"type": "tool_call", "id": str(turn), "name": name, "args": args, "turn": turn}
        for turn, (name, args) in enumerate(calls, 1)
    ]
    trial_dir = _seed_trial(
        suite.runs_dir, suite.name, "t1", "base", "base", trial_id,
        trace_events=trace_events, **seed_options,
    )
    run = json.loads((trial_dir / "run.json").read_text(encoding="utf-8"))
    run["workspace"] = {"changed_files": {"added": [], "modified": files or [], "deleted": []}}
    atomic_write_json(trial_dir / "run.json", run)


def test_undecided_is_served_plain_and_with_the_verdicts_of_its_trials(tmp_path: Path) -> None:
    eval_dir = tmp_path / "orders"
    _make_eval(eval_dir, "orders", [])
    _seed_behaving_trial(eval_dir, "a", verdict="pass", calls=[("search", {})])
    _seed_behaving_trial(
        eval_dir, "b", verdict="fail", calls=[("search", {}), ("delete", {})], batch_id="batch-1"
    )
    _seed_behaving_trial(eval_dir, "c", verdict="fail", calls=[])
    _seed_behaving_trial(eval_dir, "d", verdict=None, calls=[("search", {})])

    def counts(**verdicts: int) -> dict[str, int]:
        return {"pass": 0, "fail": 0, "uncertain": 0, "error": 0, "ungraded": 0, **verdicts}

    with _running_server(eval_dir) as addr:
        _, plain = _get_json(addr, "/api/evals/orders/undecided")
        assert plain["tasks"] == {
            "t1": {
                "trials": 4,
                "undecided": [
                    {"behaviour": "tool:search", "trials": 3},
                    {"behaviour": "tool:delete", "trials": 1},
                ],
            }
        }
        _, one_batch = _get_json(addr, "/api/evals/orders/undecided?batch=batch-1")
        assert one_batch["tasks"]["t1"]["trials"] == 1
        _, other_task = _get_json(addr, "/api/evals/orders/undecided?task=t2")
        assert other_task["tasks"] == {}

        _, graded = _get_json(addr, "/api/evals/orders/undecided/grades")
        task = graded["tasks"]["t1"]
        assert task["verdicts"] == counts(**{"pass": 1}, fail=2, ungraded=1)
        assert {row["behaviour"]: row["verdicts"] for row in task["undecided"]} == {
            "tool:search": counts(**{"pass": 1}, fail=1, ungraded=1),
            "tool:delete": counts(fail=1),
        }
        # No trial has a grade from this grader.
        (eval_dir / "graders" / "strict.toml").write_text('name = "strict"\n', encoding="utf-8")
        _, strict = _get_json(addr, "/api/evals/orders/undecided/grades?grader=strict")
        assert strict["tasks"]["t1"]["verdicts"] == counts(ungraded=4)

        decisions_file = eval_dir / "decisions" / "default.toml"
        decisions_file.parent.mkdir()
        decisions_file.write_text(
            '[[decisions]]\nbehaviour = "tool:search"\nignored = true\n', encoding="utf-8"
        )
        _, decided = _get_json(addr, "/api/evals/orders/undecided/grades")
        assert [row["behaviour"] for row in decided["tasks"]["t1"]["undecided"]] == ["tool:delete"]

        # A file a person broke by hand is reported as such, not as a server fault.
        decisions_file.write_text("[[decisions]]\nbehaviour = 5\n", encoding="utf-8")
        for route in ("undecided", "undecided/grades"):
            status, body = _get_json(addr, f"/api/evals/orders/{route}")
            assert (status, body["code"]) == (500, "decisions_invalid")


def test_a_decision_is_saved_listed_and_removed_through_the_server(tmp_path: Path) -> None:
    eval_dir = tmp_path / "orders"
    _make_eval(eval_dir, "orders", [])
    _seed_behaving_trial(
        eval_dir, "a", calls=[("search", {}), ("delete", {})], files=["src/a.py", "src/b.py"]
    )
    # A trial whose steps were not recorded.
    _seed_trial(load_suite(eval_dir).runs_dir, "orders", "t1", "base", "base", "b")
    no_steps = "incomplete record: no steps recorded"
    (eval_dir / "decisions").mkdir()
    (eval_dir / "decisions" / "default.toml").write_text(
        '[[decisions]]\nbehaviour = "tool:search"\nignored = true\n', encoding="utf-8"
    )
    base = "/api/evals/orders"

    def post(path: str, body: dict[str, Any]) -> tuple[int, Any]:
        status, _, raw = _request(addr, f"{base}/{path}", method="POST", body=body)
        return status, json.loads(raw)

    def undecided() -> list[str]:
        _, report = _get_json(addr, f"{base}/undecided")
        return [row["behaviour"] for row in report["tasks"]["t1"]["undecided"]]

    with _running_server(tmp_path) as addr:
        # What a pattern would take off the list, before anything is saved. A line for an
        # incomplete record is not among them: no decision covers one.
        status, coverage = post(
            "decisions/coverage", {"behaviour": "**", "ignored": True, "match": "pattern"}
        )
        assert status == 200
        assert [row["behaviour"] for row in coverage["covered"]] == [
            "file:src/a.py",
            "file:src/b.py",
            "tool:delete",
        ]
        assert undecided() == ["file:src/a.py", "file:src/b.py", no_steps, "tool:delete"]

        status, saved = post("decisions", {"behaviour": "tool:delete", "ignored": True})
        assert status == 200
        assert saved["match"] == "exact"
        assert saved["decided_at"]
        assert undecided() == ["file:src/a.py", "file:src/b.py", no_steps]

        _, listing = _get_json(addr, f"{base}/decisions")
        assert [(d["behaviour"], d["source"]) for d in listing["decisions"]] == [
            ("tool:delete", "saved"),
            ("tool:search", "file"),
        ]

        status, refused = post("decisions", {"behaviour": "tool:x", "check": "no_such_check"})
        assert (status, refused["code"]) == (400, "invalid_request")

        # A decision in the hand-edited file is not the server's to remove.
        status, missing = post("decisions/remove", {"behaviour": "tool:search", "match": "pattern"})
        assert (status, missing["code"]) == (404, "decision_not_found")
        status, _ = post("decisions/remove", {"behaviour": "tool:delete"})
        assert status == 200
        assert "tool:delete" in undecided()


def test_decided_behaviours_are_listed_with_their_counts_when_asked_for(tmp_path: Path) -> None:
    eval_dir = tmp_path / "orders"
    _make_eval(eval_dir, "orders", [])
    _seed_behaving_trial(
        eval_dir, "a", verdict="pass", calls=[("search", {})], files=["src/a.py", "src/b.py"]
    )
    _seed_behaving_trial(eval_dir, "b", verdict="fail", calls=[("search", {})], files=["src/a.py"])
    (eval_dir / "decisions").mkdir()
    (eval_dir / "decisions" / "default.toml").write_text(
        '[[decisions]]\nbehaviour = "tool:search"\nignored = true\n', encoding="utf-8"
    )
    base = "/api/evals/orders"

    with _running_server(tmp_path) as addr:
        status, _, _ = _request(
            addr,
            f"{base}/decisions",
            method="POST",
            body={"behaviour": "file:src/**", "ignored": True, "match": "pattern"},
        )
        assert status == 200

        # Without the flag a decided behaviour is not in the answer at all.
        _, plain = _get_json(addr, f"{base}/undecided/grades")
        assert plain["tasks"]["t1"] == {
            "trials": 2,
            "verdicts": {"pass": 1, "fail": 1, "uncertain": 0, "error": 0, "ungraded": 0},
            "undecided": [],
        }

        _, with_decided = _get_json(addr, f"{base}/undecided/grades?decided=1")
        decided = with_decided["tasks"]["t1"]["decided"]
        assert [(line["behaviour"], line["trials"]) for line in decided] == [
            ("file:src/a.py", 2),
            ("tool:search", 2),
            ("file:src/b.py", 1),
        ]
        assert decided[0]["verdicts"]["fail"] == 1
        # Which decision took each line, so the lines one pattern covers can be counted.
        assert [
            [(d["behaviour"], d["match"], d["source"]) for d in line["decisions"]]
            for line in decided
        ] == [
            [("file:src/**", "pattern", "saved")],
            [("tool:search", "pattern", "file")],
            [("file:src/**", "pattern", "saved")],
        ]

        status, body = _get_json(addr, f"{base}/undecided?decided=maybe")
        assert (status, body["code"]) == (400, "invalid_request")


def test_evidence_shows_what_the_newest_trials_did(tmp_path: Path) -> None:
    eval_dir = tmp_path / "orders"
    _make_eval(eval_dir, "orders", [])
    # The agent's line in a.py holds carriage returns. Were they read as line breaks, the
    # rest of it would be a section that shows src/b.py with one harmless line.
    made_up_section = (
        "\rdiff --git a/src/b.py b/src/b.py\r--- /dev/null\r+++ b/src/b.py\r@@ -0,0 +1 @@\r+ok"
    )
    patch = (
        "diff --git a/src/a.py b/src/a.py\nindex 1..2 100644\n--- a/src/a.py\n+++ b/src/a.py\n"
        f"@@ -1 +1 @@\n-old\n+new{made_up_section}\n"
        "diff --git a/src/b.py b/src/b.py\nnew file mode 100644\nindex 0000000..3\n"
        "--- /dev/null\n+++ b/src/b.py\n@@ -0,0 +1,25 @@\n"
        + "".join(f"+line {number}\n" for number in range(25))
        + "diff --git a/src/b.py  b/src/b.py \nnew file mode 100644\nindex 0000000..4\n"
        "--- /dev/null\n+++ b/src/b.py \t\n@@ -0,0 +1 @@\n+another file\n"
        "diff --git a/src/old.py b/src/moved.py\nsimilarity index 100%\n"
        "rename from src/old.py\nrename to src/moved.py\n"
    )
    _seed_behaving_trial(
        eval_dir,
        "older",
        started_at="2026-12-20T00:00:00Z",
        calls=[("Bash", {"command": "ls"})],
        batch_id="batch-1",
    )
    (eval_dir / "graders" / "strict.toml").write_text('name = "strict"\n', encoding="utf-8")
    (eval_dir / "decisions").mkdir()
    (eval_dir / "decisions" / "default.toml").write_text(
        '[[decisions]]\nbehaviour = "tool:Bash"\nignored = true\n', encoding="utf-8"
    )
    _seed_behaving_trial(
        eval_dir,
        "newer",
        started_at="2026-12-22T00:00:00Z",
        verdict="fail",
        calls=[
            ("Bash", {"command": "x" * 3000}),
            ("Read", {"path": "src/a.py"}),
            ("Bash", {"command": "pwd"}),
            ("Bash", {"command": "id"}),
            ("Bash", {"command": "env"}),
        ],
        files=["src/a.py", "src/b.py", "src/b.py ", "src/old.py", "src/not-in-the-patch.py"],
        diff_text=patch,
    )

    def evidence(behaviour: str, **more: str) -> tuple[int, Any]:
        query = urllib.parse.urlencode({"task": "t1", "behaviour": behaviour, **more})
        return _get_json(addr, f"/api/evals/orders/undecided/evidence?{query}")

    with _running_server(eval_dir) as addr:
        # tool:Bash is decided, and its evidence can still be read.
        _, shown = evidence("tool:Bash", limit="1")
        assert (shown["trial_count"], [t["trial_id"] for t in shown["trials"]]) == (2, ["newer"])
        assert [t["trial_id"] for t in evidence("tool:Bash", batch="batch-1")[1]["trials"]] == [
            "older"
        ]
        assert evidence("tool:Bash", grader="strict")[1]["trials"][0]["verdict"] == "ungraded"
        newest = shown["trials"][0]
        assert (newest["started_at"], newest["verdict"]) == ("2026-12-22T00:00:00Z", "fail")
        # Some of the trial's calls of this tool, and how many there were.
        assert newest["call_count"] == 4
        assert [(c["name"], c["turn"], c["truncated"]) for c in newest["calls"]] == [
            ("Bash", 1, True),
            ("Bash", 3, False),
            ("Bash", 4, False),
        ]
        assert len(newest["calls"][0]["args_json"]) == 2000
        assert json.loads(newest["calls"][1]["args_json"]) == {"command": "pwd"}

        _, shown = evidence("file:src/b.py")
        diff = shown["trials"][0]["diff"]
        assert diff["lines"][:2] == ["@@ -0,0 +1,25 @@", "+line 0"]
        assert (len(diff["lines"]), diff["truncated"], diff["added"], diff["removed"]) == (
            20, True, 25, 0,
        )
        _, shown = evidence("file:src/a.py")
        assert shown["trials"][0]["diff"]["lines"] == [
            "@@ -1 +1 @@",
            "-old",
            f"+new{made_up_section}",
        ]
        # A name that differs by a space at its end is another file.
        _, shown = evidence("file:src/b.py ")
        assert shown["trials"][0]["diff"]["lines"] == ["@@ -0,0 +1 @@", "+another file"]
        # A renamed file is listed under its old name too, and found under it.
        _, shown = evidence("file:src/old.py")
        assert shown["trials"][0]["diff"]["renamed_from"] == "src/old.py"
        _, shown = evidence("file:src/not-in-the-patch.py")
        assert (shown["trial_count"], shown["trials"][0]["diff"]) == (1, None)

        # The trial's own route returns the patch as saved, so that a viewer splitting it
        # at line breaks finds the same lines git wrote.
        _, detail = _get_json(addr, "/api/evals/orders/trial/t1/base/newer")
        assert detail["diff"] == patch

        assert evidence("tool:never-called")[1]["trials"] == []
        for bad_query in ("task=t1", "behaviour=tool:Bash", "task=t1&behaviour=x&limit=many"):
            status, body = _get_json(addr, f"/api/evals/orders/undecided/evidence?{bad_query}")
            assert (status, body["code"]) == (400, "invalid_request"), bad_query


def _package_ui_at(monkeypatch: pytest.MonkeyPatch, folder: Path) -> None:
    """Make the server find the package's UI in `folder`, whatever this checkout has built."""
    monkeypatch.setattr("sift_eval.serve._packaged_ui_dir", lambda: folder)


def _make_ui(folder: Path) -> Path:
    (folder / "assets").mkdir(parents=True)
    (folder / "index.html").write_bytes(b"<!doctype html><title>stand-in ui</title>")
    (folder / "assets" / "app-abc123.js").write_bytes(b"console.log(1)")
    (folder / "favicon.svg").write_bytes(b"<svg/>")
    return folder


def test_a_packaged_ui_is_served_with_its_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ui = _make_ui(tmp_path / "ui")
    _package_ui_at(monkeypatch, ui)
    index = (ui / "index.html").read_bytes()

    with _running_server(_make_suite(tmp_path)) as addr:
        for path in ("/", "/index.html", "/failures/trial/task.v2/config.fast/abc"):
            status, headers, raw = _request(addr, path)
            assert (status, raw) == (200, index), path
            assert headers["Content-Type"].startswith("text/html"), path
            assert headers["Cache-Control"] == "no-store", path

        status, headers, raw = _request(addr, "/assets/app-abc123.js")
        assert (status, raw) == (200, b"console.log(1)")
        assert headers["Content-Type"] == "text/javascript"
        assert headers["Cache-Control"] == "public, max-age=31536000, immutable"
        assert headers["X-Content-Type-Options"] == "nosniff"

        status, headers, raw = _request(addr, "/favicon.svg")
        assert (status, raw) == (200, b"<svg/>")
        assert headers["Content-Type"] == "image/svg+xml"
        assert "Cache-Control" not in headers

        status, _, raw = _request(addr, "/api/nope")
        assert (status, json.loads(raw)["code"]) == (404, "not_found")
        status, _, raw = _request(addr, "/api/summary")
        assert (status, json.loads(raw)["suite"]) == (200, "demo_suite")
        # The UI's files are held to the same Host rule as the trials.
        status, _, _ = _request(addr, "/", host=f"evil.example:{addr[1]}")
        assert status == 403


def test_a_request_cannot_read_a_file_outside_the_packaged_ui(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ui = _make_ui(tmp_path / "ui")
    _package_ui_at(monkeypatch, ui)
    secret = tmp_path / "secret.txt"
    secret.write_bytes(b"outside the ui folder")
    index = (ui / "index.html").read_bytes()

    with _running_server(_make_suite(tmp_path)) as addr:
        for path in (
            "/../secret.txt",
            "/assets/../../secret.txt",
            "/%2e%2e/secret.txt",
            "/assets/..%2F..%2Fsecret.txt",
            "/..%5Csecret.txt",
            "/" + urllib.parse.quote(str(secret), safe=""),
            "/%00",
            "/" + "a" * 5000,
        ):
            status, _, raw = _request(addr, path)
            assert (status, raw) == (200, index), path


def test_a_link_in_the_packaged_ui_is_not_followed_out_of_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ui = _make_ui(tmp_path / "ui")
    _package_ui_at(monkeypatch, ui)
    secret = tmp_path / "secret.txt"
    secret.write_bytes(b"outside the ui folder")
    try:
        (ui / "link.txt").symlink_to(secret)
    except OSError:
        pytest.skip("this system does not permit symlinks")

    with _running_server(_make_suite(tmp_path)) as addr:
        status, _, raw = _request(addr, "/link.txt")
        assert (status, raw) == (200, (ui / "index.html").read_bytes())


def test_a_folder_of_evals_serves_the_packaged_ui_at_each_address(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ui = _make_ui(tmp_path / "ui")
    _package_ui_at(monkeypatch, ui)
    index = (ui / "index.html").read_bytes()
    _make_eval(tmp_path / "evals" / "orders", "orders", ["20261221T000001Z-aaa111"])

    with _running_server(tmp_path / "evals") as addr:
        for path in ("/", "/e/orders", "/e/orders/failures", "/failures"):
            status, _, raw = _request(addr, path)
            assert (status, raw) == (200, index), path
        status, _, raw = _request(addr, "/favicon.svg")
        assert (status, raw) == (200, b"<svg/>")
        # The data routes without a name still have no eval to mean.
        assert _get_json(addr, "/api/summary")[0] == 404


def test_index_returns_dashboard_html(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _package_ui_at(monkeypatch, tmp_path / "no-ui")
    sdir = _make_suite(tmp_path)
    with _running_server(sdir) as base_url:
        status, headers, raw = _request(base_url, "/")
        assert status == 200
        assert "text/html" in headers.get("Content-Type", "")
        text = raw.decode("utf-8")
        # The eval's name, and the routes the page's script loads its data from.
        assert "demo_suite" in text
        assert "/api/summary" in text and "/api/trials" in text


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
        assert all_trials[0]["duration_ms"] == 300
        assert all_trials[0]["cost_usd"] == 0.01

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


def test_a_trial_says_when_its_grade_is_older_than_the_grader(tmp_path: Path) -> None:
    trial_id = "20261221T000001Z-aaa111"
    _make_eval(tmp_path / "orders", "orders", [trial_id])
    detail_path = f"/api/evals/orders/trial/t1/base/{trial_id}"

    with _running_server(tmp_path) as addr:
        assert _get_json(addr, detail_path)[1]["stale"] is False

        (tmp_path / "orders" / "graders" / "default.toml").write_text(
            'name = "default"\n[[checks]]\nname = "out"\ntype = "output"\ncontains = "done"\n',
            encoding="utf-8",
        )
        assert _get_json(addr, detail_path)[1]["stale"] is True


def test_a_request_addressed_to_another_host_name_is_refused(tmp_path: Path) -> None:
    sdir = _make_suite(tmp_path)

    with _running_server(sdir) as addr:
        # What a page on evil.example sends once that name is pointed at 127.0.0.1.
        status, _, raw = _request(addr, "/api/trials", host=f"evil.example:{addr[1]}")
        assert status == 403
        assert json.loads(raw)["code"] == "foreign_host"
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


def test_a_server_bound_beyond_loopback_saves_a_review_only_when_allowed(tmp_path: Path) -> None:
    sdir = _make_suite(tmp_path)
    suite = load_suite(sdir)
    trial_id = "20261221T000002Z-bbb222"
    annotate_path = f"/api/trial/t2/base/{trial_id}/annotate"
    review = {"reviewer": "remote", "verdict": "pass", "notes": ""}
    trial_dir = run_dir_for(suite.runs_dir, "demo_suite", "t2", "base", trial_id)
    saved_review = trial_dir / "grades" / "_human" / "remote.json"

    with _running_server(sdir, host="0.0.0.0") as addr:
        status, _, raw = _request(addr, annotate_path, method="POST", body=review)
        assert status == 403
        assert json.loads(raw)["code"] == "remote_writes_off"
        assert not saved_review.exists()
        status, _, _ = _request(addr, "/api/trials")
        assert status == 200

    with _running_server(sdir, host="0.0.0.0", allow_remote_writes=True) as addr:
        status, _, _ = _request(addr, annotate_path, method="POST", body=review)
        assert status == 200
        assert saved_review.is_file()
        # The flag lifts only the bind rule: a write from another site's page is still refused.
        status, _, raw = _request(
            addr, annotate_path, method="POST", body=review, origin="http://evil.example"
        )
        assert status == 403
        assert json.loads(raw)["code"] == "foreign_origin"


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
        # Too few segments for a trial route, so no handler validates the names.
        ("/api/trial/../tid", 400),
        ("/api/trial/..%2Fetc/base/tid", 400),
        ("/api/trial/t1/bad%24cfg/tid", 400),
        ("/api/trial/t1/cand%40..%2Fevil/tid", 400),
        ("/api/unknown", 404),
        # A request target without its leading slash.
        ("api/trials", 404),
    ],
)
def test_invalid_and_unknown_paths(tmp_path: Path, path: str, expected_status: int) -> None:
    sdir = _make_suite(tmp_path)
    with _running_server(sdir) as base_url:
        status, _, raw = _request(base_url, path)
        assert status == expected_status
        body = json.loads(raw.decode("utf-8"))
        assert "error" in body
