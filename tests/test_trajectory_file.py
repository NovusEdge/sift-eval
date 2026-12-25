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
    # Not splitlines: it also breaks on U+2028, which the file may hold inside a string.
    lines = filter(None, (run_dir / TRAJECTORY_FILE).read_text(encoding="utf-8").split("\n"))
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
    # The reply lines alone add up to 54. Claude Code's result line reports the real total.
    assert session["session"]["final_metrics"]["total_output_tokens"] == 1287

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


def test_opencode_output_becomes_a_trajectory(tmp_path: Path):
    # The opencode fixtures are real output of opencode 1.18.33 against a stand-in provider.
    output = (FIXTURES / "opencode_stream.jsonl").read_text(encoding="utf-8")

    warnings = _record(tmp_path, "opencode", output, requested_model="google/gemini-x")

    assert warnings == []
    (session,) = _records(tmp_path, "session")
    assert session["session_id"] == "ses_d5a7c6031ffeM2US5xTjQz9on3"
    totals = session["session"]["final_metrics"]
    # Two model calls of 60 input, 40 cached, 20 output and 50 reasoning tokens. opencode
    # reports cached apart from input and reasoning apart from output; ATIF counts them inside.
    assert totals["total_input_tokens"] == 2 * (60 + 40)
    assert totals["total_output_tokens"] == 2 * (20 + 50)
    (root,) = _records(tmp_path, "trajectory")
    # opencode prints no model name, so the config's stands in.
    assert root["trajectory"]["agent"]["model"]["name"] == "google/gemini-x"
    call_step, answer_step = _records(tmp_path, "step")
    assert [part["type"] for part in call_step["step"]["content"]] == ["reasoning", "text", "action"]
    (command,) = call_step["step"]["actions"]
    assert (command["name"], command["errored"]) == ("bash", False)
    assert command["output"][0]["text"] == "rate-limit\nhi\n"
    assert answer_step["step"]["content"][0]["text"] == "all\u2028done"


def test_opencode_steps_after_a_compaction_keep_their_own_token_counts(tmp_path: Path):
    output = (FIXTURES / "opencode_compaction.jsonl").read_text(encoding="utf-8")

    warnings = _record(tmp_path, "opencode", output)

    assert warnings == []
    steps = _records(tmp_path, "step")
    # Three model calls with no tool call between them stay three steps.
    assert [step["step"]["metrics"]["input_tokens"] for step in steps] == [99000, 100, 100]
    # The "Continue if you have next steps" text opencode adds is not the agent's.
    assert "Continue" not in json.dumps(steps)


def test_a_tool_call_opencode_rejected_is_an_errored_action(tmp_path: Path):
    output = (FIXTURES / "opencode_rejected.jsonl").read_text(encoding="utf-8")

    _record(tmp_path, "opencode", output)

    (action,) = [a for step in _records(tmp_path, "step") for a in step["step"]["actions"]]
    assert action["errored"] is True
    assert "rejected permission" in action["output"][0]["text"]


def test_an_opencode_run_cut_off_inside_a_step_keeps_that_steps_parts(tmp_path: Path):
    lines = (FIXTURES / "opencode_stream.jsonl").read_text(encoding="utf-8").split("\n")
    # Through the tool call: the step never reached its step_finish line.
    cut_off = "\n".join(lines[:4]) + "\n" + lines[4][:40]

    warnings = _record(tmp_path, "opencode", cut_off, succeeded=False, timed_out=True)

    assert warnings == []
    (step,) = _records(tmp_path, "step")
    assert [action["name"] for action in step["step"]["actions"]] == ["bash"]


@pytest.mark.parametrize("program", ["claude", "codex"])
def test_the_configs_effort_is_recorded_as_requested_when_the_program_prints_none(
    tmp_path: Path, program: str
):
    output = (FIXTURES / f"{program}_stream.jsonl").read_text(encoding="utf-8")

    warnings = _record(tmp_path, program, output, requested_effort="high")

    assert warnings == []
    model = _records(tmp_path, "trajectory")[0]["trajectory"]["agent"]["model"]
    assert model["reasoning_effort"] == "high"
    assert model["extensions"]["dev.sift-eval"] == {"reasoning_effort_source": "requested"}


def test_the_configs_model_stands_in_for_codex_only(tmp_path: Path):
    for program in ("codex", "claude"):
        run_dir = tmp_path / program
        run_dir.mkdir()
        output = (FIXTURES / f"{program}_stream.jsonl").read_text(encoding="utf-8")
        _record(run_dir, program, output, requested_model="asked-for-model")

    codex_model = _records(tmp_path / "codex", "trajectory")[0]["trajectory"]["agent"]["model"]
    assert codex_model["name"] == "asked-for-model"
    assert codex_model["extensions"]["dev.sift-eval"] == {"name_source": "requested"}
    # Claude Code prints the model that answered, which can differ from the one asked for.
    claude_model = _records(tmp_path / "claude", "trajectory")[0]["trajectory"]["agent"]["model"]
    assert claude_model == {"name": "claude-haiku-5-5", "provider": "anthropic"}


def test_pi_reports_its_own_effort_so_the_configs_value_is_not_used(tmp_path: Path):
    output = (FIXTURES / "pi_stream.jsonl").read_text()

    _record(tmp_path, "pi", output, requested_effort="high")

    (root,) = _records(tmp_path, "trajectory")
    assert root["trajectory"]["agent"]["model"]["reasoning_effort"] == "medium"
    assert "extensions" not in root["trajectory"]["agent"]["model"]


def test_pi_output_becomes_a_trajectory(tmp_path: Path):
    warnings = _record(tmp_path, "pi", (FIXTURES / "pi_stream.jsonl").read_text())

    assert warnings == []
    (session,) = _records(tmp_path, "session")
    assert session["session_id"] == "01a2a546-3e68-72b7-ad99-5fd7845a5a52"
    totals = session["session"]["final_metrics"]
    # pi reports cached tokens apart from input; ATIF counts them inside the input total.
    assert totals["total_input_tokens"] == 27017 + 2139 + 24968
    assert totals["total_output_tokens"] == 70 + 42
    assert totals["total_cost_usd"] > 0

    (root,) = _records(tmp_path, "trajectory")
    assert root["trajectory"]["status"] == "completed"
    assert root["trajectory"]["agent"] == {
        "name": "pi",
        "version": "9.9.9",
        "model": {
            "name": "gemini-4-neon",
            "provider": "google-vertex",
            "reasoning_effort": "medium",
        },
        "tools": [{"name": "read"}, {"name": "bash"}],
    }
    user_step, call_step, answer_step = _records(tmp_path, "step")
    assert user_step["step"]["source"] == "user"
    (action,) = call_step["step"]["actions"]
    assert (action["name"], action["arguments"]["path"]) == ("read", "notes.txt")
    assert action["output"][0]["text"] == "hello\n"
    assert answer_step["step"]["content"][0]["text"] == "done"


def test_a_pi_run_cut_off_before_the_tool_result_keeps_the_call(tmp_path: Path):
    lines = (FIXTURES / "pi_stream.jsonl").read_text().splitlines()
    # Through the assistant message that makes the call, then half of the next line.
    cut_off = "\n".join(lines[:6]) + "\n" + lines[6][:40]

    warnings = _record(tmp_path, "pi", cut_off, succeeded=False, timed_out=True)

    assert warnings == []
    (root,) = _records(tmp_path, "trajectory")
    assert root["trajectory"]["status"] == "cancelled"
    _user_step, call_step = _records(tmp_path, "step")
    assert call_step["step"]["actions"][0]["name"] == "read"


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


def test_a_subagent_started_by_a_subagent_links_to_the_one_that_started_it(tmp_path: Path):
    lines = (FIXTURES / "claude_stream.jsonl").read_text().splitlines()
    # Line 6 is the first subagent's Read call. Here that call stands in for an Agent call,
    # and line 11, a later reply, is made to come from the subagent it started.
    inner_call = json.loads(lines[6])["message"]["content"][0]["id"]
    nested_reply = json.loads(lines[11])
    nested_reply["parent_tool_use_id"] = inner_call
    nested_reply["uuid"] = "00000000-0000-4000-8000-000000000001"
    nested_reply["message"]["content"][0]["id"] = "toolu_nested"

    warnings = _record(tmp_path, "claude", "\n".join([*lines, json.dumps(nested_reply)]))

    assert warnings == []
    parents = {
        record["trajectory_id"]: record["trajectory"].get("parent_trajectory_id")
        for record in _records(tmp_path, "trajectory")
    }
    assert parents[f"{CLAUDE_SESSION}#{inner_call}"] == f"{CLAUDE_SESSION}#{AGENT_CALL}"
    assert parents[f"{CLAUDE_SESSION}#{AGENT_CALL}"] == CLAUDE_SESSION


def test_a_subagent_with_no_step_does_not_cost_the_other_trajectories(tmp_path: Path):
    lines = (FIXTURES / "claude_stream.jsonl").read_text().splitlines()
    stray = {"type": "system", "subtype": "status", "parent_tool_use_id": "toolu_never_replied"}

    warnings = _record(tmp_path, "claude", "\n".join([*lines, json.dumps(stray)]))

    assert warnings == []
    assert len(_records(tmp_path, "trajectory")) == 2


def test_a_tool_result_holding_a_line_separator_character_is_kept(tmp_path: Path):
    text = (FIXTURES / "claude_stream.jsonl").read_text(encoding="utf-8")
    # U+2028 is legal unescaped inside a JSON string, and str.splitlines breaks on it.
    with_separator = text.replace('"1\\thello\\n2\\t"', '"1\\thello\u2028more\\n2\\t"', 1)
    assert with_separator != text

    _record(tmp_path, "claude", with_separator)

    outputs = [
        action["output"][0]["text"]
        for step in _records(tmp_path, "step")
        for action in step["step"].get("actions", [])
        if action["name"] == "Read"
    ]
    assert any("hello\u2028more" in output for output in outputs)


def test_a_trajectory_the_runner_wrote_is_kept_even_when_it_cannot_be_read(tmp_path: Path):
    own_file = tmp_path / TRAJECTORY_FILE
    # Gzip's magic bytes with nothing after them: the package raises on it.
    own_file.write_bytes(b"\x1f\x8b\x08\x00")

    warnings = _record(tmp_path, "claude", (FIXTURES / "claude_stream.jsonl").read_text())

    assert len(warnings) == 1
    assert own_file.read_bytes() == b"\x1f\x8b\x08\x00"


def test_a_crash_while_converting_is_a_warning_and_never_an_exception(tmp_path, monkeypatch):
    def crash(*args, **kwargs):
        raise RecursionError("maximum recursion depth exceeded")

    monkeypatch.setattr("sift_eval.trajectory_file._convert", crash)

    warnings = _record(tmp_path, "claude", (FIXTURES / "claude_stream.jsonl").read_text())

    assert len(warnings) == 1
    assert not (tmp_path / TRAJECTORY_FILE).exists()


def _suite_with_a_claude_runner(tmp_path: Path, runner_extra: str = "") -> Path:
    """A suite whose runner prints the Claude Code fixture, after running `runner_extra`."""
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
        f"{runner_extra}"
        f"sys.stdout.buffer.write(pathlib.Path({str(FIXTURES / 'claude_stream.jsonl')!r}).read_bytes())\n"
    )
    runner.chmod(runner.stat().st_mode | stat.S_IEXEC)
    (suite / "eval.toml").write_text(
        'name = "demo"\ndefault_config = "default"\ndefault_grader = "default"\n'
    )
    (suite / "tasks" / "t1.toml").write_text(
        f'name = "t1"\nprompt = "p1"\nworkspace = "{workspace.as_posix()}"\n'
    )
    (suite / "configs" / "default.toml").write_text('name = "default"\nrunner = "../run.py"\n')
    (suite / "graders" / "default.toml").write_text(
        'name = "default"\n[[checks]]\nname = "out"\ntype = "output"\ncontains = "done"\n'
    )
    return suite


def test_a_trial_run_by_a_known_program_gets_a_trajectory_file(tmp_path: Path):
    suite = _suite_with_a_claude_runner(tmp_path)

    run_suite(suite, n=1)

    ((run_dir, run),) = discover_runs(suite / "runs", "demo")[0]
    assert run.status == "ok"
    assert run.warnings == []
    (session,) = _records(run_dir, "session")
    assert session["session_id"] == CLAUDE_SESSION
    (root, _subagent) = _records(run_dir, "trajectory")
    assert root["trajectory"]["agent"]["version"] == "2.1.355"
    # run.json repeats the few facts a report needs, beside what the runner reported.
    assert run.agent == {
        "program": "claude",
        "version": "2.1.355",
        "model": "claude-haiku-5-5",
        "session_id": CLAUDE_SESSION,
        "provider": "anthropic",
        "models": ["claude-haiku-5-5"],
        "subagents": 1,
        "loaded": {
            "plugins": [],
            "skills": ["example-skill"],
            "mcp_servers": ["example"],
            "hooks_run": 0,
        },
    }


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no FIFO")
def test_a_trial_whose_diff_cannot_be_captured_is_not_recorded_as_completed(
    tmp_path: Path, monkeypatch
):
    # git waits for a writer on a FIFO it takes for a file, so the capture runs out of time.
    monkeypatch.setattr("sift_eval.workspace._CAPTURE_TIMEOUT_SECS", 1.0)
    suite = _suite_with_a_claude_runner(tmp_path, "os.mkfifo('.gitignore')\n")

    run_suite(suite, n=1)

    ((run_dir, run),) = discover_runs(suite / "runs", "demo")[0]
    assert run.status == "agent_error"
    (root, _subagent) = _records(run_dir, "trajectory")
    assert root["trajectory"]["status"] == "failed"
