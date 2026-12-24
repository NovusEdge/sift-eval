"""Reading a saved `diff.patch` one file at a time."""

from __future__ import annotations

import re
from collections.abc import Container
from dataclasses import dataclass
from pathlib import Path

_SECTION_START = re.compile(r"^(?=diff --git )", re.MULTILINE)
_FIRST_HUNK = re.compile(r"^@@ ", re.MULTILINE)
# `a/` and `b/`, or the letters git picks under diff.mnemonicPrefix.
_SIDE_PREFIX = re.compile(r"^[a-z]/")


@dataclass
class PatchFile:
    path: str = ""
    """The file's path after the change, or before it when the change deletes the file."""
    renamed_from: str | None = None
    hunk_text: str = ""
    """Each hunk's header and lines, as git wrote them, without the last line's newline."""
    added: int = 0
    removed: int = 0
    is_binary: bool = False
    is_new: bool = False
    """The change creates the path: as a new file, as the new side of a change of type, or
    as the place a file is renamed or copied to."""


def read_patch(path: Path) -> str:
    """A saved patch's text, with every line ending as git wrote it.

    `Path.read_text` would turn a lone carriage return into a line break. A file the agent
    wrote can hold one inside a line, and the rest of that line would then read as lines
    of the patch itself: a made-up section for another file, or an added line without
    its `+`.
    """
    return path.read_bytes().decode("utf-8", "replace")


def _unquoted(text: str) -> str:
    """A path from a patch header, without the quoting git adds."""
    # git ends a path that holds a space with a tab.
    text = text.removesuffix("\t")
    if len(text) < 2 or not (text[0] == text[-1] == '"'):
        return text
    try:
        # Inside the quotes git escapes C-style, and writes each byte of a non-ASCII
        # character as its own octal escape.
        escaped_bytes = text[1:-1].encode("utf-8").decode("unicode_escape")
        return escaped_bytes.encode("latin-1").decode("utf-8", "replace")
    except ValueError:
        return text


def _without_side(text: str) -> str:
    return _SIDE_PREFIX.sub("", _unquoted(text), count=1)


def _path_named_twice(both_sides: str) -> str:
    """The path in `a/<path> b/<path>`, or "" when the two sides differ.

    A path may itself hold ` b/`, so the line splits for certain only at its middle.
    """
    middle = len(both_sides) // 2
    if len(both_sides) % 2 == 0 or both_sides[middle] != " ":
        return ""
    old, new = _without_side(both_sides[:middle]), _without_side(both_sides[middle + 1 :])
    return new if old == new else ""


def _read_header(header: str) -> PatchFile:
    lines = header.split("\n")
    changed = PatchFile(path=_path_named_twice(lines[0].removeprefix("diff --git ")))
    for line in lines[1:]:
        if line.startswith(("--- ", "+++ ")):
            if _unquoted(line[4:]) != "/dev/null":
                changed.path = _without_side(line[4:])
        elif line.startswith("rename from "):
            changed.renamed_from = _unquoted(line.removeprefix("rename from "))
        elif line.startswith(("rename to ", "copy to ")):
            changed.path = _unquoted(line.partition(" to ")[2])
            changed.is_new = True
        elif line.startswith(("Binary files ", "GIT binary patch")):
            changed.is_binary = True
        elif line.startswith("new file mode "):
            changed.is_new = True
    return changed


def patch_files(patch_text: str, only_paths: Container[str] | None = None) -> list[PatchFile]:
    """The files a `git diff` patch changes, in the patch's order.

    With `only_paths`, only the files that have one of them as their path or as the path
    they were renamed from. A change of a file's type is two entries with one path.

    What a line is follows from where it stands, never from how it reads. Every line of a
    hunk starts with a space, `+`, `-` or a backslash, so a line starting `diff --git `
    opens a file wherever it stands, and after a file's first `@@` line nothing is a
    header: the added line `++ b/x`, written `+++ b/x`, stays an added line.
    """
    # A patch cut off at max_diff_bytes ends inside a line; half a line is not shown as one.
    whole_lines = patch_text.rpartition("\n")[0]
    files: list[PatchFile] = []
    for section in _SECTION_START.split(whole_lines):
        if not section.startswith("diff --git "):
            continue
        first_hunk = _FIRST_HUNK.search(section)
        header_end = first_hunk.start() if first_hunk else len(section)
        changed = _read_header(section[:header_end].removesuffix("\n"))
        is_wanted = only_paths is None or (
            changed.path in only_paths or changed.renamed_from in only_paths
        )
        if not is_wanted:
            continue
        hunk_text = section[header_end:].removesuffix("\n")
        changed.hunk_text = hunk_text
        # The text starts with a hunk header, so each `+` or `-` counted starts a later line.
        changed.added = hunk_text.count("\n+")
        changed.removed = hunk_text.count("\n-")
        files.append(changed)
    return files
