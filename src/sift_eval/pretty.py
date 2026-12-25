"""Terminal styling, active only when the optional ``pretty`` extra is installed.

cli.py asks console_for() for a console and falls back to plain print() when
it returns None, so piped output, --json and --md never pass through here.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from contextlib import contextmanager
from typing import Any, Iterator, TextIO

from sift_eval.verdict import describe

try:
    from rich import box
    from rich.console import Console
    from rich.measure import Measurement
    from rich.panel import Panel
    from rich.progress import (
        BarColumn,
        MofNCompleteColumn,
        Progress,
        TextColumn,
        TimeElapsedColumn,
    )
    from rich.table import Table
    from rich.text import Text
except ImportError:
    Console = None

VERDICT_STYLE = {"pass": "green", "fail": "red", "uncertain": "yellow", "error": "magenta"}
_VERDICT_COUNTS_HEADER = "P/F/U/E"
_UNLIMITED_WIDTH = 10_000


def console_for(stream: TextIO) -> Console | None:
    """A console for ``stream``, or None when rich is missing or the stream is not a terminal."""
    if Console is None or not stream.isatty():
        return None
    return Console(file=stream, highlight=False)


def help_formatter() -> type[argparse.HelpFormatter]:
    # --help goes to stdout and usage errors to stderr, but RichHelpFormatter
    # decides on colour from stdout alone and rewords headings even when piped.
    if console_for(sys.stdout) is None or console_for(sys.stderr) is None:
        return argparse.HelpFormatter
    try:
        from rich_argparse import RichHelpFormatter
    except ImportError:
        return argparse.HelpFormatter
    return RichHelpFormatter


def _verdict_counts(cell: str) -> Text:
    counts = Text()
    for number, style in zip(cell.split("/"), VERDICT_STYLE.values()):
        if counts:
            counts.append("/")
        counts.append(number, style=style if number != "0" else "dim")
    return counts


def print_report(
    console: Console,
    preamble: list[str],
    tables: list[tuple[str | None, list[str], list[list[str]]]],
    comparison_lines: list[str] | None = None,
) -> None:
    for line in preamble:
        console.print(Text(line, style="yellow" if line.startswith("Warning:") else ""))
    for index, (title, headers, rows) in enumerate(tables):
        if title is not None:
            console.print()
            console.print(Text(title, style="bold"))
        table = _report_table(headers, rows, bordered=True)
        # console.measure() clamps to the console's width, so it cannot say whether the table overflows.
        unclamped = console.options.update(width=_UNLIMITED_WIDTH)
        if Measurement.get(console, unclamped, table).maximum > console.width:
            table = _report_table(headers, rows, bordered=False)
        console.print(table)
        if index == 0:
            for line in comparison_lines or []:
                console.print(Text(line))


def _report_table(headers: list[str], rows: list[list[str]], *, bordered: bool) -> Table:
    if bordered:
        table = Table(box=box.ROUNDED, border_style="dim", header_style="bold")
    else:
        # Single-space gaps keep the summary table inside 80 columns; fold wraps
        # what still does not fit, where rich's default would cut it off.
        table = Table(box=None, pad_edge=False, collapse_padding=True, header_style="bold")
    for index, header in enumerate(headers):
        table.add_column(Text(header), justify="left" if index == 0 else "right", overflow="fold")
    for row in rows:
        table.add_row(*(_report_cell(header, cell) for header, cell in zip(headers, row)))
    return table


def _report_cell(header: str, cell: str) -> Text:
    if header == _VERDICT_COUNTS_HEADER:
        return _verdict_counts(cell)
    if cell == "100.0%":
        return Text(cell, style="green")
    if cell == "0.0%":
        return Text(cell, style="red")
    return Text(cell)


def print_gate(console: Console, *, passed: bool, config_slug: str, reasons: list[str]) -> None:
    colour = "green" if passed else "red"
    result = Text.assemble(
        ("GATE PASS" if passed else "GATE FAIL", f"bold {colour}"),
        f" ({config_slug})" if passed else f" ({config_slug}):",
    )
    for reason in reasons:
        result.append(f"\n  - {reason}")
    console.print(Panel.fit(result, border_style=colour))


def run_summary_fields(summary: Any) -> list[tuple[str, Any]]:
    """The fields of the line `sift run` ends on, for its plain and its styled form alike."""
    counts = ("executed", "ok", "agent_error", "infra_error", "graded")
    fields = [*((name, getattr(summary, name)) for name in counts), ("batch", summary.batch_id)]
    if summary.batch_name is not None:
        # Quoted, since a name can hold spaces and `=`.
        fields.append(("name", json.dumps(summary.batch_name, ensure_ascii=False)))
    return fields


def print_run_summary(console: Console, summary: Any) -> None:
    """The same key=value line cli.py prints, with failures in red."""
    line = Text()
    for name, value in run_summary_fields(summary):
        failed = name.endswith("_error") and value > 0
        line.append(f"{name}=", style="dim")
        line.append(f"{value} ", style="bold red" if failed else "bold")
    line.rstrip()
    console.print(line, soft_wrap=True)


def print_grade(console: Console, grader_name: str, grade: Any) -> None:
    console.print()
    console.print(
        Text.assemble(
            f"Grade ({grader_name}): ",
            (grade.verdict, f"bold {VERDICT_STYLE.get(grade.verdict, '')}"),
            (f" (hash={grade.grader_hash[:12]})", "dim"),
        )
    )
    if grade.graded_verdict is not None:
        console.print(f"  Graded verdict: {describe(grade.graded_verdict)}")
    for check in grade.checks:
        score = f" score={check.score:.2f}" if check.score is not None else ""
        if not check.counted:
            score += " (not counted)"
        # A note can repeat a path holding a lone surrogate, which no stream encodes.
        notes = check.notes.encode("utf-8", "backslashreplace").decode("utf-8")
        console.print(
            Text.assemble(
                "  - [",
                (check.verdict, VERDICT_STYLE.get(check.verdict, "")),
                f"] {check.name} ({check.type}/{check.layer}){score}: {notes}",
            )
        )


class _RunProgress:
    """The on_progress callback for run_suite, drawing one bar for the whole run."""

    def __init__(self, progress: Progress) -> None:
        self._progress = progress
        self._task_id: Any = None
        self.counts: Counter[str] = Counter()

    def __call__(self, done: int, total: int, record: Any) -> None:
        if total == 0:
            return
        if self._task_id is None:
            self._task_id = self._progress.add_task("trials", total=total, counts="")
        if record is not None:
            self.counts[record.status] += 1
        summary = "  ".join(f"{status} {count}" for status, count in sorted(self.counts.items()))
        self._progress.update(self._task_id, completed=done, counts=summary)


@contextmanager
def run_progress(console: Console) -> Iterator[_RunProgress]:
    # transient: the bar is erased when the run ends, so the summary line cli.py prints stays the last output.
    progress = Progress(
        TextColumn("[bold]trials"),
        BarColumn(),
        MofNCompleteColumn(),
        TextColumn("{task.fields[counts]}"),
        TimeElapsedColumn(),
        console=console,
        transient=True,
        # Redirecting a piped stderr would move it onto this console.
        redirect_stderr=sys.stderr.isatty(),
    )
    with progress:
        yield _RunProgress(progress)
