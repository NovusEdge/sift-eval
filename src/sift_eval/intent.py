"""An eval's intent.md: which of its text is about which task."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path

from sift_eval.models import TaskSpec

INTENT_FILE = "intent.md"
# Markdown's own rules: up to three spaces before each of these, a fence of three or more
# backticks or tildes, and a heading can also be a line of text with = or - under it.
_HEADING = re.compile(r" {0,3}(#{1,6})[ \t]+(\S.*)")
_FENCE = re.compile(r" {0,3}(`{3,}|~{3,})(.*)")
_UNDERLINE = re.compile(r" {0,3}(?:=+|-+)[ \t]*")


def read_intent(suite_root: Path) -> str:
    """Empty without a file that can be read. `sift validate` says what is wrong with it."""
    try:
        return (suite_root / INTENT_FILE).read_bytes().decode("utf-8-sig", "replace")
    except OSError:
        return ""


def tasks_with_intent(tasks: Mapping[str, TaskSpec], text: str) -> dict[str, TaskSpec]:
    """`tasks`, each with its part of an intent.md that holds `text`."""
    return {
        name: replace(task, intent=intent_for_task(text, name)) for name, task in tasks.items()
    }


def intent_for_task(text: str, task: str) -> str:
    """The text for every task, before the first `##` heading, and that under the task's name."""
    shared, sections = intent_sections(text)
    return "\n\n".join(filter(None, (shared, sections.get(task, ""))))


def intent_sections(text: str) -> tuple[str, dict[str, str]]:
    """The shared text, and each `##` section's by name, in the order of first appearance.

    A name used twice has both texts. A heading with nothing under it has no entry.
    """
    lines = text.splitlines()
    headings = [
        (line_no, name) for line_no, marks, name in markdown_headings(text)[0] if marks == "##"
    ]
    ends = [line_no - 1 for line_no, _ in headings] + [len(lines)]
    shared = "\n".join(lines[: ends[0]]).strip()
    parts: dict[str, list[str]] = {}
    for (start, name), end in zip(headings, ends[1:], strict=True):
        if body := "\n".join(lines[start:end]).strip():
            parts.setdefault(name, []).append(body)
    return shared, {name: "\n\n".join(bodies) for name, bodies in parts.items()}


def markdown_headings(text: str) -> tuple[list[tuple[int, str, str]], int | None]:
    """Each heading as (line number, its #s, its text), and the line of a fence left open.

    An underlined heading has no #s. What a fenced code block holds is not a heading.
    """
    headings: list[tuple[int, str, str]] = []
    fence = ""
    fence_line = None
    previous_line = ""
    for line_no, line in enumerate(text.splitlines(), 1):
        if marker := _FENCE.fullmatch(line):
            run, rest = marker.groups()
            # Backticks after the opening ones make it code inside a line of text.
            if not fence and (run[0] == "~" or "`" not in rest):
                fence, fence_line = run, line_no
            elif fence and run.startswith(fence) and not rest.strip():
                fence, fence_line = "", None
            previous_line = ""
            continue
        if fence:
            continue
        if heading := _HEADING.fullmatch(line):
            headings.append((line_no, heading[1], _without_closing_marks(heading[2])))
        elif previous_line and _UNDERLINE.fullmatch(line):
            headings.append((line_no - 1, "", previous_line))
        previous_line = line.strip()
    return headings, fence_line


def _without_closing_marks(raw: str) -> str:
    """A heading's text without the closing #s Markdown allows: `## name ##`."""
    text = raw.rstrip()
    unclosed = text.rstrip("#")
    return unclosed.rstrip() if unclosed.endswith((" ", "\t")) else text
