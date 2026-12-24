"""Reading a saved `diff.patch` one file at a time."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_HUNK_HEADER = re.compile(r"@@ -\d+(?:,(\d+))? \+\d+(?:,(\d+))? @@")
# `a/` and `b/`, or the letters git picks under diff.mnemonicPrefix.
_SIDE_PREFIX = re.compile(r"[a-z]/")


@dataclass
class PatchFile:
    path: str = ""
    """The file's path after the change, or before it when the change deletes the file."""
    renamed_from: str | None = None
    hunk_lines: list[str] = field(default_factory=list)
    """Each hunk's header and lines, as git wrote them."""
    added: int = 0
    removed: int = 0
    is_binary: bool = False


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


def patch_files(patch_text: str) -> list[PatchFile]:
    """The files a `git diff` patch changes, in the patch's order.

    Hunk lines are counted off against their hunk's header, so a changed line that looks
    like a header is never read as one: the added line `++ b/x` is written `+++ b/x`.
    """
    files: list[PatchFile] = []
    old_left = new_left = 0
    for line in patch_text.split("\n"):
        # No line of a hunk starts with a `d`, so this is a new file wherever it appears.
        if line.startswith("diff --git "):
            files.append(PatchFile(path=_path_named_twice(line[len("diff --git ") :])))
            old_left = new_left = 0
            continue
        if not files:
            continue
        current = files[-1]
        if old_left > 0 or new_left > 0:
            if line.startswith("+"):
                new_left -= 1
                current.added += 1
            elif line.startswith("-"):
                old_left -= 1
                current.removed += 1
            elif not line.startswith("\\"):
                old_left -= 1
                new_left -= 1
            current.hunk_lines.append(line)
            continue

        hunk = _HUNK_HEADER.match(line)
        if hunk:
            old_left, new_left = int(hunk[1] or 1), int(hunk[2] or 1)
            current.hunk_lines.append(line)
        elif line.startswith("\\"):
            # "\ No newline at end of file" after a hunk's last line.
            current.hunk_lines.append(line)
        elif line.startswith(("--- ", "+++ ")):
            if _unquoted(line[4:]) != "/dev/null":
                current.path = _without_side(line[4:])
        elif line.startswith("rename from "):
            current.renamed_from = _unquoted(line[len("rename from ") :])
        elif line.startswith("rename to "):
            current.path = _unquoted(line[len("rename to ") :])
        elif line.startswith(("Binary files ", "GIT binary patch")):
            current.is_binary = True
    return files
