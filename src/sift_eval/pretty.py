"""Terminal styling, active only when the optional ``pretty`` extra is installed.

cli.py asks console_for() for a console and falls back to plain print() when
it returns None, so piped output, --json and --md never pass through here.
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from contextlib import contextmanager
from typing import Any, Iterator, TextIO

try:
    from rich.console import Console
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
) -> None:
    for line in preamble:
        console.print(Text(line, style="yellow" if line.startswith("Warning:") else ""))
    for title, headers, rows in tables:
        if title is not None:
            console.print()
            console.print(Text(title, style="bold"))
        # Single-space gaps keep the summary table inside 80 columns; fold wraps
        # what still does not fit, where rich's default would cut it off.
        table = Table(box=None, pad_edge=False, collapse_padding=True, header_style="bold")
        for index, header in enumerate(headers):
            table.add_column(Text(header), justify="left" if index == 0 else "right", overflow="fold")
        for row in rows:
            table.add_row(
                *(
                    _verdict_counts(cell) if header == _VERDICT_COUNTS_HEADER else Text(cell)
                    for header, cell in zip(headers, row)
                )
            )
        console.print(table)


def print_gate(console: Console, *, passed: bool, config_slug: str, reasons: list[str]) -> None:
    if passed:
        console.print(Text.assemble(("GATE PASS", "bold green"), f" ({config_slug})"))
        return
    console.print(Text.assemble(("GATE FAIL", "bold red"), f" ({config_slug}):"))
    for reason in reasons:
        console.print(Text(f"  - {reason}"))


def print_grade(console: Console, grader_name: str, grade: Any) -> None:
    console.print()
    console.print(
        Text.assemble(
            f"Grade ({grader_name}): ",
            (grade.verdict, f"bold {VERDICT_STYLE.get(grade.verdict, '')}"),
            (f" (hash={grade.grader_hash[:12]})", "dim"),
        )
    )
    for check in grade.checks:
        score = f" score={check.score:.2f}" if check.score is not None else ""
        console.print(
            Text.assemble(
                "  - [",
                (check.verdict, VERDICT_STYLE.get(check.verdict, "")),
                f"] {check.name} ({check.type}/{check.layer}){score}: {check.notes}",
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
