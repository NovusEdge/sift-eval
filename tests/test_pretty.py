import argparse
import io
import subprocess
import sys
from types import SimpleNamespace

from rich.console import Console

from sift_eval import pretty
from sift_eval.cli import build_parser, main
from sift_eval.metrics import build_report, format_report_text
from sift_eval.runner import run_suite
from sift_eval.store import load_suite


class _Terminal(io.StringIO):
    def isatty(self) -> bool:
        return True


def _console(width: int) -> Console:
    # force_terminal=False: with TERM=dumb, rich otherwise reports 80 columns whatever width is given.
    return Console(file=io.StringIO(), width=width, force_terminal=False)


def _printed(console: Console) -> str:
    return console.file.getvalue()


def test_sift_runs_without_rich_and_prints_plain_text(tmp_path):
    # stdout claims to be a terminal, so only the missing package keeps the output plain.
    script = (
        "import sys\n"
        "sys.modules['rich'] = None\n"
        "sys.stdout.isatty = lambda: True\n"
        "from sift_eval.cli import main\n"
        "assert main(['init', sys.argv[1]]) == 0\n"
        "sys.exit(main(['run', sys.argv[1]]))\n"
    )

    done = subprocess.run(
        [sys.executable, "-c", script, str(tmp_path / "evals")],
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert done.returncode == 0, done.stderr
    assert "executed=1 ok=1" in done.stdout
    assert "\x1b[" not in done.stdout


def test_piped_report_is_exactly_the_plain_text(tmp_path, capsys):
    suite_dir = tmp_path / "evals"
    assert main(["init", str(suite_dir), "--template", "coding-agent"]) == 0
    assert main(["run", str(suite_dir), "-n", "2", "-g"]) == 0
    suite = load_suite(suite_dir)
    expected = format_report_text(build_report(suite, suite.default_grader, k=1), by_task=True)
    capsys.readouterr()

    assert main(["report", str(suite_dir), "--by-task"]) == 0

    assert capsys.readouterr().out == expected


def test_console_on_a_terminal_when_rich_is_installed():
    assert pretty.console_for(_Terminal()) is not None


def test_piped_help_keeps_the_argparse_formatter(monkeypatch):
    monkeypatch.setattr(sys, "stdout", io.StringIO())
    monkeypatch.setattr(sys, "stderr", _Terminal())
    assert build_parser().formatter_class is argparse.HelpFormatter


def test_help_without_rich_argparse(monkeypatch):
    monkeypatch.setattr(sys, "stdout", _Terminal())
    monkeypatch.setattr(sys, "stderr", _Terminal())
    monkeypatch.setitem(sys.modules, "rich_argparse", None)
    assert build_parser().formatter_class is argparse.HelpFormatter


def test_square_brackets_print_as_written():
    console = _console(200)
    check = SimpleNamespace(
        verdict="fail",
        name="says_fixed",
        type="output",
        layer="outcome",
        score=None,
        counted=True,
        notes="output missing [bold]fixed[/bold]",
    )
    pretty.print_report(console, [], [(None, ["Task"], [["fix[red]bug"]])])
    pretty.print_grade(console, "default", SimpleNamespace(verdict="fail", grader_hash="8391cbb4c60b", checks=[check], graded_verdict=None))
    assert "fix[red]bug" in _printed(console)
    assert "output missing [bold]fixed[/bold]" in _printed(console)


def test_a_note_the_terminal_cannot_encode_prints_escaped():
    written = io.BytesIO()
    console = Console(file=io.TextIOWrapper(written, encoding="utf-8"), width=200)
    check = SimpleNamespace(
        verdict="fail",
        name="hidden",
        type="overlay_guard",
        layer="behavior",
        score=0.0,
        counted=True,
        notes="read /overlays/t/a\ud800",
    )

    pretty.print_grade(console, "default", SimpleNamespace(verdict="fail", grader_hash="8391cbb4c60b", checks=[check], graded_verdict=None))
    console.file.flush()

    assert b"\\ud800" in written.getvalue()


def test_styled_run_summary_is_the_plain_line_unwrapped():
    summary = SimpleNamespace(
        executed=3, ok=2, agent_error=1, infra_error=0, graded=3, batch_id="20261224T000000Z-ab12"
    )
    # Narrower than the line: a styled line that wrapped would no longer match.
    console = _console(40)

    pretty.print_run_summary(console, summary)

    assert _printed(console) == (
        "executed=3 ok=2 agent_error=1 infra_error=0 graded=3 batch=20261224T000000Z-ab12\n"
    )


def test_run_suite_reports_progress_for_every_trial(tmp_path):
    suite_dir = tmp_path / "evals"
    assert main(["init", str(suite_dir), "--template", "coding-agent"]) == 0
    calls: list[tuple[int, int, str | None]] = []

    def on_progress(done, total, record):
        calls.append((done, total, record.status if record else None))

    summary = run_suite(suite_dir, n=2, on_progress=on_progress)

    assert summary.executed == 2
    assert calls == [(0, 2, None), (1, 2, "ok"), (2, 2, "ok")]
