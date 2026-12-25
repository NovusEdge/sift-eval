from __future__ import annotations

import http.client
import json
import os
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from pydantic import TypeAdapter
from small_eval import GRADER, make_eval, save_trial
from test_serve import _request, _running_server

from sift_eval import api_models as models
from sift_eval import proposals
from sift_eval.agent_activity import ActivityFile, activity_folder
from sift_eval.batches import save_batch_name
from sift_eval.store import load_suite


@contextmanager
def _open_page(addr: tuple[str, int]) -> Iterator[Iterator[list[str]]]:
    """What each event says has changed. Reading fails when none comes for 5 seconds."""
    connection = http.client.HTTPConnection(*addr, timeout=5)
    connection.request("GET", "/api/events")
    answer = connection.getresponse()
    assert answer.headers["Content-Type"].startswith("text/event-stream")
    lines = iter(answer.readline, b"")
    try:
        yield (
            json.loads(line.removeprefix(b"data:"))["changed"]
            for line in lines
            if line.startswith(b"data:")
        )
    finally:
        connection.close()


def test_an_open_page_hears_of_each_change_and_of_nothing_else(tmp_path: Path) -> None:
    root = make_eval(tmp_path / "evals" / "orders")
    suite = load_suite(root)
    with _running_server(root.parent) as addr, _open_page(addr) as events:
        # Read after this one, so that a change made before it is not missed.
        assert next(events) == ["agents", "proposals", "batches", "trials"]

        agent = ActivityFile([root])
        agent.connected("codex", "0.179.0")
        assert next(events) == ["agents"]
        # Its file is written again every few seconds. That is no news.
        agent.refresh()
        time.sleep(1)

        # The first proposal also makes the folder.
        proposal = proposals.propose_change(
            suite,
            grader="default",
            base_sha256=proposals.grader_sha256((root / "graders" / "default.toml").read_bytes()),
            new_text=GRADER + "# why\n",
            title="t",
            reason="r",
            agent="codex",
        )
        assert next(events) == ["proposals"]
        proposals.add_comment(suite, proposal.id, "Why?")
        assert next(events) == ["proposals"]

        # An agent that was killed changes no file.
        [file] = activity_folder().iterdir()
        a_minute_ago = time.time() - 60
        os.utime(file, (a_minute_ago, a_minute_ago))
        assert next(events) == ["agents"]


def test_an_open_page_hears_of_saved_trials_grades_and_batch_records(tmp_path: Path) -> None:
    root = make_eval(tmp_path / "evals" / "orders")
    with _running_server(root.parent) as addr, _open_page(addr) as events:
        next(events)
        trial_dir = save_trial(root, "20261225T100000Z-aaa111")
        assert next(events) == ["trials"]
        # By a grader that is not the eval's default.
        grade = trial_dir / "grades" / "other" / "grade.json"
        grade.parent.mkdir(parents=True)
        grade.write_text("{}", encoding="utf-8")
        assert next(events) == ["trials"]
        save_batch_name(root / "runs" / "orders", "20261225T100000Z-abc123", "nightly")
        assert next(events) == ["batches"]


def test_a_server_stops_while_a_page_is_open(tmp_path: Path) -> None:
    root = make_eval(tmp_path / "orders")
    with _running_server(root) as addr:
        connection = http.client.HTTPConnection(*addr, timeout=5)
        connection.request("GET", "/api/events")
        assert connection.getresponse().status == 200
        stopping_since = time.monotonic()
    assert time.monotonic() - stopping_since < 4
    connection.close()


def test_only_agents_that_work_on_what_is_served_are_listed(tmp_path: Path) -> None:
    root = make_eval(tmp_path / "evals" / "orders")
    elsewhere = make_eval(tmp_path / "other" / "billing", name="billing")
    linked = tmp_path / "linked"
    linked.mkdir()
    (linked / "orders").symlink_to(root, target_is_directory=True)
    for client, path in (
        ("one", root),
        ("all", root.parent),
        ("elsewhere", elsewhere),
        # Its evals would be direct children of the folder, and there are none.
        ("too far up", tmp_path),
    ):
        agent = ActivityFile([path])
        agent.connected(client, "1")
        agent.record("read_trial", {"eval": path.name})

    def listed(served: Path) -> set[str]:
        with _running_server(served) as addr:
            answer = json.loads(_request(addr, "/api/agents")[2])
        TypeAdapter(models.AgentList).validate_python(answer, strict=True)
        return {agent["client"] for agent in answer["agents"]}

    assert listed(root) == {"one", "all"}
    assert listed(root.parent) == {"one", "all"}
    assert listed(linked) == {"one", "all"}
    assert listed(elsewhere) == {"elsewhere"}
