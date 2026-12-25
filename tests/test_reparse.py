from __future__ import annotations

import hashlib
import json
import stat
import sys
from pathlib import Path

from sift_eval import run_suite
from sift_eval.adapters.trace_parsers import KNOWN_PARSERS, PARSER_REVISION, parse_agent_output
from sift_eval.cli import main
from sift_eval.grader import grade_suite
from sift_eval.metrics import build_report
from sift_eval.reparse import reparse_suite
from sift_eval.store import discover_runs, load_suite, read_grade, read_trace_jsonl

_FIXTURES = Path(__file__).parent / "fixtures"

_CODEX_OUTPUT = "\n".join(
    json.dumps(row)
    for row in (
        {"type": "item.completed", "item": {"id": "i1", "type": "command_execution", "command": "ls"}},
        {"type": "item.completed", "item": {"id": "i2", "type": "agent_message", "text": "done"}},
        {"type": "turn.completed", "usage": {"input_tokens": 1000, "output_tokens": 10}},
    )
)


def _suite_with_one_codex_trial(tmp_path: Path) -> Path:
    suite = tmp_path / "evals"
    for part in ("tasks", "configs", "graders"):
        (suite / part).mkdir(parents=True)
    runner = suite / "run.py"
    runner.write_text(f"#!{sys.executable}\nprint({_CODEX_OUTPUT!r})\n", encoding="utf-8")
    runner.chmod(runner.stat().st_mode | stat.S_IEXEC)
    (suite / "eval.toml").write_text(
        'name = "demo"\ndefault_config = "default"\ndefault_grader = "default"\n'
    )
    (suite / "tasks" / "t1.toml").write_text('name = "t1"\nprompt = "p"\n')
    (suite / "configs" / "default.toml").write_text(
        'name = "default"\nrunner = "../run.py"\ntrace_parser = "codex"\n'
    )
    (suite / "graders" / "default.toml").write_text(
        'name = "default"\n[[checks]]\nname = "calls"\ntype = "trajectory"\nmax_tool_calls = 1\n'
    )
    run_suite(suite, tasks=["t1"], n=1)
    grade_suite(load_suite(suite))
    return suite


def _the_trial(suite: Path):
    loaded = load_suite(suite)
    ((trial_dir, run),), _ = discover_runs(loaded.runs_dir, loaded.name)
    return trial_dir, run


def _as_an_earlier_parser_left_it(trial_dir: Path) -> list[dict]:
    """The trial as saved by a parser that recorded each action twice, before sift saved
    which parser wrote a trace: the state of 90 real Codex trials."""
    events = read_trace_jsonl(trial_dir / "trace.jsonl")
    doubled = [*events, *(event for event in events if event.get("type") == "tool_call")]
    (trial_dir / "trace.jsonl").write_text(
        "".join(json.dumps(event) + "\n" for event in doubled), encoding="utf-8"
    )
    record = json.loads((trial_dir / "run.json").read_text())
    del record["trace_from"]
    (trial_dir / "run.json").write_text(json.dumps(record), encoding="utf-8")
    return doubled


def test_reparse_rewrites_an_old_trace_keeps_it_and_makes_the_grade_stale(tmp_path: Path):
    suite = _suite_with_one_codex_trial(tmp_path)
    trial_dir, run = _the_trial(suite)
    current_events = read_trace_jsonl(trial_dir / "trace.jsonl")
    old_events = _as_an_earlier_parser_left_it(trial_dir)
    grade_suite(load_suite(suite), regrade=True)
    assert read_grade(trial_dir, "default").verdict == "fail"  # two calls counted, limit 1
    before = build_report(load_suite(suite), "default")["configs"]["default"]
    assert before["read_by_an_earlier_parser"] == 1

    result = reparse_suite(load_suite(suite))

    assert result["counts"] == {"rewritten": 1, "unchanged": 0, "skipped": 0}
    assert read_trace_jsonl(trial_dir / "trace.jsonl") == current_events
    assert read_trace_jsonl(trial_dir / "trace.jsonl.before-reparse") == old_events
    _, reparsed = _the_trial(suite)
    assert reparsed.trace_from == run.trace_from
    assert reparsed.trace_from["parser_revision"] == PARSER_REVISION
    assert reparsed.usage == run.usage

    report = build_report(load_suite(suite), "default")["configs"]["default"]
    assert report["read_by_an_earlier_parser"] == 0
    assert report["counts"]["stale"] == 1
    # The old grade is not thrown away, and a plain `sift grade` does not trust it.
    summary = grade_suite(load_suite(suite))
    assert summary.stale_detected == 1
    grade_suite(load_suite(suite), regrade=True)
    assert read_grade(trial_dir, "default").verdict == "pass"


def test_reparse_leaves_a_trial_alone_that_the_current_parser_reads_the_same(tmp_path: Path):
    suite = _suite_with_one_codex_trial(tmp_path)
    trial_dir, _ = _the_trial(suite)
    saved = {path.name: path.read_bytes() for path in trial_dir.rglob("*") if path.is_file()}

    result = reparse_suite(load_suite(suite))

    assert result["counts"] == {"rewritten": 0, "unchanged": 1, "skipped": 0}
    assert {path.name: path.read_bytes() for path in trial_dir.rglob("*") if path.is_file()} == saved


def test_a_dry_run_names_the_trial_and_writes_nothing(tmp_path: Path, capsys):
    suite = _suite_with_one_codex_trial(tmp_path)
    trial_dir, _ = _the_trial(suite)
    _as_an_earlier_parser_left_it(trial_dir)
    saved = {path.name: path.read_bytes() for path in trial_dir.rglob("*") if path.is_file()}

    assert main(["reparse", str(suite), "--dry-run", "--json"]) == 0

    result = json.loads(capsys.readouterr().out)
    (trial,) = result["trials"]
    # One line fewer: the tool call the earlier parser recorded twice.
    assert (trial["result"], trial["events_before"] - trial["events_after"]) == ("rewritten", 1)
    assert {path.name: path.read_bytes() for path in trial_dir.rglob("*") if path.is_file()} == saved


def test_a_trace_the_runner_wrote_is_not_reparsed(tmp_path: Path):
    """Sift has no output to read it from, and the runner's trace is the record."""
    suite = _suite_with_one_codex_trial(tmp_path)
    trial_dir, _ = _the_trial(suite)
    record = json.loads((trial_dir / "run.json").read_text())
    record.update(trace_written_by="runner", trace_from=None)
    (trial_dir / "run.json").write_text(json.dumps(record), encoding="utf-8")
    (trial_dir / "trace.jsonl").write_text("", encoding="utf-8")

    result = reparse_suite(load_suite(suite))

    assert result["counts"]["skipped"] == 1
    assert (trial_dir / "trace.jsonl").read_text() == ""


# The parsers' output for every fixture, at each revision. A new digest under the same
# revision would let trials read by two different parsers pass as read by one.
_DIGEST_AT_REVISION = {
    1: "0396b57bc659c232c185122fe0034c5b03743919521db221366c7b33c628f5df",
    2: "647c03dd2d4737e96f8b6e9506b58adcdb723a3f3872e47e736d8e0eae981675",
}


def test_the_parser_revision_goes_up_when_the_parsers_output_changes():
    digest = hashlib.sha256()
    for parser in KNOWN_PARSERS:
        for fixture in sorted(_FIXTURES.glob(f"{parser}_*.jsonl")):
            parsed = parse_agent_output(parser, fixture.read_text(encoding="utf-8"))
            digest.update(json.dumps(parsed, sort_keys=True).encode())

    assert digest.hexdigest() == _DIGEST_AT_REVISION.get(PARSER_REVISION), (
        "what the parsers make of tests/fixtures changed: add 1 to PARSER_REVISION in "
        "adapters/trace_parsers.py and add the new digest here under that number"
    )
