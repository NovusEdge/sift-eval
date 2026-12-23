import argparse
import io
import sys
from types import SimpleNamespace

import pytest
from rich.console import Console

from sift_eval import pretty
from sift_eval.cli import build_parser, main
from sift_eval.metrics import build_report, format_report_text
from sift_eval.runner import run_suite
from sift_eval.store import load_suite


class _Terminal(io.StringIO):
    def isatty(self) -> bool:
        return True


def _recording_console() -> Console:
    return Console(file=io.StringIO(), force_terminal=True, color_system="standard", width=200)


def _text(console: Console) -> str:
    return console.file.getvalue()


def test_no_console_when_the_stream_is_not_a_terminal():
    assert pretty.console_for(io.StringIO()) is None


def test_no_console_when_rich_is_not_installed(monkeypatch):
    monkeypatch.setattr(pretty, "Console", None)
    assert pretty.console_for(_Terminal()) is None


def test_console_for_a_terminal_when_rich_is_installed():
    assert pretty.console_for(_Terminal()) is not None


def test_report_colours_each_verdict_count():
    console = _recording_console()
    pretty.print_report(
        console,
        ["Suite: demo | Grader: default | k=1", "Warning: 1 stale grade(s) detected", ""],
        [(None, ["Config", "Suite Pass", "P/F/U/E"], [["default", "66.7%", "2/1/0/0"]])],
    )
    out = _text(console)
    assert "Suite: demo" in out
    assert "66.7%" in out
    # 32 is green and 31 is red in the standard palette.
    assert "\x1b[32m2\x1b[0m" in out
    assert "\x1b[31m1\x1b[0m" in out


def test_report_prints_task_names_that_look_like_markup():
    console = _recording_console()
    pretty.print_report(console, [], [("Per-task breakdown (a):", ["Task"], [["fix[bold]bug"]])])
    assert "fix[bold]bug" in _text(console)


def test_narrow_terminal_wraps_report_cells_without_cutting_them():
    console = Console(file=io.StringIO(), width=20)
    pretty.print_report(console, [], [(None, ["Config", "AgentErr", "InfraErr"], [["a-long-config-name", "123456", "7"]])])
    out = _text(console)
    assert "…" not in out


def test_gate_result_names_the_config_and_every_reason():
    console = _recording_console()
    pretty.print_gate(console, passed=False, config_slug="default", reasons=["suite_pass_rate=0.0% < min_pass_rate=80.0%"])
    out = _text(console)
    assert "GATE FAIL" in out
    assert "(default)" in out
    assert "suite_pass_rate=0.0% < min_pass_rate=80.0%" in out


def test_grade_lists_each_check_with_its_verdict():
    console = _recording_console()
    grade = SimpleNamespace(
        verdict="fail",
        grader_hash="8391cbb4c60b0000",
        checks=[
            SimpleNamespace(verdict="pass", name="diff_guard", type="diff_guard", layer="behavior", score=1.0, notes="diff clean"),
            SimpleNamespace(verdict="fail", name="says_fixed", type="output", layer="outcome", score=None, notes="output missing [fixed]"),
        ],
    )
    pretty.print_grade(console, "default", grade)
    out = _text(console)
    assert "Grade (default): " in out
    assert "(hash=8391cbb4c60b)" in out
    assert "diff_guard (diff_guard/behavior) score=1.00: diff clean" in out
    assert "says_fixed (output/outcome): output missing [fixed]" in out


def test_run_progress_counts_trials_by_status():
    console = _recording_console()
    with pretty.run_progress(console) as on_progress:
        on_progress(0, 2, None)
        on_progress(1, 2, SimpleNamespace(status="ok"))
        on_progress(2, 2, SimpleNamespace(status="agent_error"))
        assert on_progress.counts == {"ok": 1, "agent_error": 1}


def test_run_suite_reports_progress_for_every_trial(tmp_path):
    suite_dir = tmp_path / "evals"
    assert main(["init", str(suite_dir), "--template", "coding-agent"]) == 0
    calls: list[tuple[int, int, str | None]] = []

    def on_progress(done, total, record):
        calls.append((done, total, record.status if record else None))

    summary = run_suite(suite_dir, n=2, on_progress=on_progress)

    assert summary.executed == 2
    assert calls == [(0, 2, None), (1, 2, "ok"), (2, 2, "ok")]


def test_piped_report_is_exactly_the_plain_text(tmp_path, capsys):
    suite_dir = tmp_path / "evals"
    assert main(["init", str(suite_dir), "--template", "coding-agent"]) == 0
    assert main(["run", str(suite_dir), "-n", "2", "-g"]) == 0
    suite = load_suite(suite_dir)
    expected = format_report_text(build_report(suite, suite.default_grader, k=1), by_task=True)
    capsys.readouterr()

    assert main(["report", str(suite_dir), "--by-task"]) == 0

    assert capsys.readouterr().out == expected


def test_piped_help_keeps_the_argparse_formatter():
    assert build_parser().formatter_class is argparse.HelpFormatter


@pytest.mark.parametrize("installed", [True, False])
def test_help_renders_with_and_without_rich_argparse(monkeypatch, installed):
    monkeypatch.setattr(sys, "stdout", _Terminal())
    monkeypatch.setattr(sys, "stderr", _Terminal())
    if not installed:
        monkeypatch.setitem(sys.modules, "rich_argparse", None)
    parser = build_parser()
    assert "Execute trials for a suite" in parser.format_help()
    assert "--regrade" in parser._subparsers._group_actions[0].choices["grade"].format_help()
