from __future__ import annotations

import os
import time
from pathlib import Path

import pytest

from sift_eval.agent_activity import ActivityFile, activity_folder, connected_agents


@pytest.fixture(autouse=True)
def _own_cache_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))


def test_an_agent_is_listed_while_its_server_runs(tmp_path: Path) -> None:
    activity = ActivityFile([tmp_path])
    activity.refresh()
    # A client starts its servers before anyone uses them. Nobody is there yet.
    assert connected_agents() == []

    activity.connected("codex", "0.179.0")
    for number in range(60):
        activity.record("read_trial", {"trial_id": f"trial {number}"})
    [agent] = connected_agents()
    assert (agent.client, agent.client_version, agent.paths) == (
        "codex",
        "0.179.0",
        [str(tmp_path)],
    )
    assert [call.about["trial_id"] for call in agent.calls][-1] == "trial 59"
    assert len(agent.calls) == 50

    activity.remove()
    assert connected_agents() == []


def test_a_killed_server_is_no_longer_listed_and_its_file_goes_in_time(tmp_path: Path) -> None:
    killed = ActivityFile([tmp_path])
    killed.connected("claude-code", "2.1.355")
    [left_behind] = activity_folder().iterdir()
    a_minute_ago = time.time() - 60
    os.utime(left_behind, (a_minute_ago, a_minute_ago))
    assert connected_agents() == []

    days_ago = time.time() - 3 * 24 * 3600
    os.utime(left_behind, (days_ago, days_ago))
    ActivityFile([tmp_path]).connected("codex", "0.179.0")
    assert not left_behind.exists()


def test_a_damaged_file_hides_no_other_agent(tmp_path: Path) -> None:
    ActivityFile([tmp_path]).connected("codex", "0.179.0")
    (activity_folder() / "half.json").write_text('{"id": ', encoding="utf-8")
    assert [agent.client for agent in connected_agents()] == ["codex"]
