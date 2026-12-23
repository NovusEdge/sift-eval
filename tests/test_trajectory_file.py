import json
import stat
import sys
from pathlib import Path

import pytest

from sift_eval import run_suite
from sift_eval.store import discover_runs
from sift_eval.trajectory_file import TRAJECTORY_FILE, record_trajectory

# The trajectory extra needs Python 3.12, so these tests do not run on 3.11.
pytest.importorskip("atif")

FIXTURES = Path(__file__).parent / "fixtures"
CLAUDE_SESSION = "046a7471-553f-470f-b528-22bae086dbf5"
AGENT_CALL = "toolu_01KxbKLqUAkygGFSvczanisr"


def _records(run_dir: Path, kind: str) -> list[dict]:
    lines = (run_dir / TRAJECTORY_FILE).read_text().splitlines()
    return [record for record in map(json.loads, lines) if record["type"] == kind]


def _record(tmp_path: Path, program: str, raw_output: str, **outcome) -> list[str]:
    outcome = {"succeeded": True, "timed_out": False, **outcome}
    agent = {"program": program, "version": "9.9.9"}
    return record_trajectory(tmp_path, agent=agent, raw_output=raw_output, **outcome)


def test_claude_output_becomes_a_trajectory_with_its_subagent_apart(tmp_path: Path):
    warnings = _record(tmp_path, "claude", (FIXTURES / "claude_stream.jsonl").read_text())

    assert warnings == []
    (session,) = _records(tmp_path, "session")
    assert session["session_id"] == CLAUDE_SESSION
    assert session["session"]["final_metrics"]["total_cost_usd"] == pytest.approx(0.016068675)
    assert session["session"]["final_metrics"]["cost_source"] == "reported"
    assert session["session"]["final_metrics"]["total_input_tokens"] > 0

    root, subagent = _records(tmp_path, "trajectory")
    assert root["trajectory"]["status"] == "completed"
    assert root["trajectory"]["agent"]["version"] == "9.9.9"
    assert root["trajectory"]["agent"]["model"] == {
        "name": "claude-haiku-5-5",
        "provider": "anthropic",
    }
    assert root["trajectory"]["agent"]["tools"] == [{"name": "Read"}, {"name": "Agent"}]
    assert root["trajectory"]["agent"]["mcp_servers"] == [{"name": "example"}]
    assert root["trajectory"]["agent"]["skills"] == [{"name": "example-skill"}]
    assert subagent["trajectory"]["parent_trajectory_id"] == root["trajectory_id"]
    assert subagent["trajectory"]["parent_reason"] == "subagent"
    assert subagent["trajectory"]["parent_action_id"] == AGENT_CALL

    steps = _records(tmp_path, "step")
    actions = {
        (step["trajectory_id"] == root["trajectory_id"], action["name"]): action
        for step in steps
        for action in step["step"].get("actions", [])
    }
    # The subagent read the file too. Its call belongs to its own trajectory, not the parent's.
    assert set(actions) == {
        (True, "Read"),
        (True, "Agent"),
        (False, "Read"),
        (False, "SubagentHandback"),
    }
    assert "hello" in actions[(True, "Read")]["output"][0]["text"]


def test_codex_output_becomes_a_trajectory(tmp_path: Path):
    warnings = _record(tmp_path, "codex", (FIXTURES / "codex_stream.jsonl").read_text())

    assert warnings == []
    (session,) = _records(tmp_path, "session")
    assert session["session_id"] == "01a2a53b-8271-7342-a020-1f7067706123"
    assert session["session"]["final_metrics"]["total_input_tokens"] == 35825
    (action,) = [a for step in _records(tmp_path, "step") for a in step["step"].get("actions", [])]
    assert "cat notes.txt" in json.dumps(action["arguments"])
    assert "hello" in action["output"][0]["text"]


def test_a_run_cut_off_at_its_timeout_keeps_the_steps_before_the_cut(tmp_path: Path):
    lines = (FIXTURES / "claude_stream.jsonl").read_text().splitlines()
    # Up to the first file read and its result, then half of the next line.
    cut_off = "\n".join(lines[:4]) + "\n" + lines[4][:80]

    warnings = _record(tmp_path, "claude", cut_off, succeeded=False, timed_out=True)

    assert warnings == []
    (root,) = _records(tmp_path, "trajectory")
    assert root["trajectory"]["status"] == "cancelled"
    (action,) = [a for step in _records(tmp_path, "step") for a in step["step"].get("actions", [])]
    assert action["name"] == "Read"
    assert "hello" in action["output"][0]["text"]


def test_output_that_cannot_be_converted_leaves_a_warning_and_no_file(tmp_path: Path):
    warnings = _record(tmp_path, "codex", "the agent crashed before printing any JSON\n")

    assert len(warnings) == 1
    assert not (tmp_path / TRAJECTORY_FILE).exists()


def test_a_trial_run_by_a_known_program_gets_a_trajectory_file(tmp_path: Path):
    suite = tmp_path / "evals"
    for folder in ("tasks", "configs", "graders"):
        (suite / folder).mkdir(parents=True)
    workspace = tmp_path / "fixture"
    workspace.mkdir()
    (workspace / "notes.txt").write_text("hello\n")
    runner = suite / "run.py"
    runner.write_text(
        f"#!{sys.executable}\n"
        "import json, os, pathlib, sys\n"
        "pathlib.Path(os.environ['SIFT_RUN_DIR'], 'agent.json').write_text(\n"
        "    json.dumps({'program': 'claude', 'version': '2.1.355'}))\n"
        f"sys.stdout.write(pathlib.Path({str(FIXTURES / 'claude_stream.jsonl')!r}).read_text())\n"
    )
    runner.chmod(runner.stat().st_mode | stat.S_IEXEC)
    (suite / "eval.toml").write_text(
        'name = "demo"\ndefault_config = "default"\ndefault_grader = "default"\n'
    )
    (suite / "tasks" / "t1.toml").write_text(
        f'name = "t1"\nprompt = "p1"\nworkspace = "{workspace}"\n'
    )
    (suite / "configs" / "default.toml").write_text('name = "default"\nrunner = "../run.py"\n')
    (suite / "graders" / "default.toml").write_text(
        'name = "default"\n[[checks]]\nname = "out"\ntype = "output"\ncontains = "done"\n'
    )

    run_suite(suite, n=1)

    ((run_dir, run),) = discover_runs(suite / "runs", "demo")[0]
    assert run.status == "ok"
    assert run.warnings == []
    (session,) = _records(run_dir, "session")
    assert session["session_id"] == CLAUDE_SESSION
    (root, _subagent) = _records(run_dir, "trajectory")
    assert root["trajectory"]["agent"]["version"] == "2.1.355"
