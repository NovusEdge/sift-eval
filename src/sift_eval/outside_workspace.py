"""What a trial's trace says the agent did outside its workspace."""

from __future__ import annotations

import os
import re
from bisect import bisect_right
from collections.abc import Iterable
from dataclasses import dataclass
from itertools import accumulate
from pathlib import Path
from typing import Any

# Every warning this module words starts with it, so a caller can count such trials.
WARNING_PREFIX = "the agent worked outside its workspace: "

# The file-writing tools of Claude Code, Codex, pi and opencode, lowercased.
_WRITING_TOOLS = frozenset(
    {"edit", "write", "multiedit", "notebookedit", "patch", "apply_patch", "file_change"}
)
_PATH_KEYS = ("file_path", "filePath", "path", "notebook_path")
_COMMAND_KEYS = ("command", "cmd")
_PATCHED_FILE = re.compile(r"^\*\*\* (?:Add|Update|Delete) File: (.+)$", re.MULTILINE)
_WINDOWS = os.name == "nt"
_SEPARATORS = "/" + os.sep
_ABSOLUTE_START = r"(?:[A-Za-z]:)?[\\/]" if _WINDOWS else "/"
# `cd /abs/folder` at the start of a command or after ; & | ( , quoted or not. cmd.exe
# changes the drive too only with `cd /d`.
_CD_TO_ABSOLUTE = re.compile(
    r"(?:^|[;&|(]\s*)cd\s+(?:--\s+"
    + (r"|/d\s+" if _WINDOWS else "")
    + rf""")?(["']?)({_ABSOLUTE_START}[^\s;&|"')]*)\1"""
)
_HOME_SPELLINGS = ("${HOME}", "$HOME", "~") + (
    ("$env:USERPROFILE", "%USERPROFILE%") if _WINDOWS else ()
)
_BASH_DRIVE = re.compile(r"\A/([A-Za-z])(?:[\\/]+|\Z)")


@dataclass(frozen=True)
class OutsideWorkspace:
    written: list[str]
    command_folders: list[str]

    def warnings(self) -> list[str]:
        found = []
        if self.written:
            found.append(f"{WARNING_PREFIX}it wrote {_listed(self.written)}")
        if self.command_folders:
            found.append(f"{WARNING_PREFIX}it ran commands in {_listed(self.command_folders)}")
        return found


@dataclass(frozen=True)
class FolderCall:
    turn: int
    tool: str
    paths: list[str]


def _listed(paths: list[str], shown: int = 5) -> str:
    more = f" and {len(paths) - shown} more" if len(paths) > shown else ""
    return ", ".join(paths[:shown]) + more


def _path_arguments(tool_input: dict[str, Any]) -> Iterable[str]:
    """The paths a tool call names in its path arguments."""
    for key in _PATH_KEYS:
        if isinstance(tool_input.get(key), str):
            yield tool_input[key]
    # Codex lists the files of one change under `changes`.
    changes = tool_input.get("changes")
    for change in changes if isinstance(changes, list) else []:
        if isinstance(change, dict) and isinstance(change.get("path"), str):
            yield change["path"]
    for value in tool_input.values():
        if isinstance(value, str) and "*** " in value:
            yield from _PATCHED_FILE.findall(value)


def _command_text(tool_input: dict[str, Any]) -> str:
    for key in _COMMAND_KEYS:
        command = tool_input.get(key)
        if isinstance(command, str):
            return command
        if isinstance(command, list):
            return " ".join(str(part) for part in command)
    return ""


def _strings(value: Any) -> Iterable[str]:
    """Every string in a tool call's arguments, at any depth, in no particular order."""
    # A stack, not recursion: a trace can nest arguments deeper than Python recurses.
    pending = [value]
    while pending:
        item = pending.pop()
        if isinstance(item, str):
            yield item
        elif isinstance(item, dict):
            pending.extend(item.values())
        elif isinstance(item, list):
            pending.extend(item)


def _native(path: str) -> str:
    r"""``path`` with the drive as Windows spells it: Git Bash writes /c/evals for C:\evals."""
    return _BASH_DRIVE.sub(r"\1:\\", path) if _WINDOWS else path


def _roots(folder: Path) -> set[str]:
    """``folder`` as written and through any link, to compare with a path in normcase."""
    return {
        os.path.normcase(path)
        for path in (os.path.normpath(str(folder)), os.path.realpath(folder))
    }


def _is_within(path: str, folder_roots: set[str]) -> bool:
    path = os.path.normcase(path)
    return any(path == root or path.startswith(root + os.sep) for root in folder_roots)


def outside_workspace(events: Iterable[dict[str, Any]], workspace: Path) -> OutsideWorkspace:
    """The files the agent's tools wrote, and the folders its commands changed to, that lie
    outside ``workspace``.

    It reads what the tools were asked to do. A command that writes elsewhere without a
    ``cd`` to an absolute folder, through a redirect or ``git -C``, leaves nothing here.
    """
    roots = _roots(workspace)

    def is_outside(path: str) -> bool:
        return not _is_within(
            os.path.normpath(os.path.join(str(workspace), _native(path))), roots
        )

    written: set[str] = set()
    command_folders: set[str] = set()
    for event in events:
        tool_input = event.get("args")
        if event.get("type") != "tool_call" or not isinstance(tool_input, dict):
            continue
        if str(event.get("name", "")).lower() in _WRITING_TOOLS:
            written.update(path for path in _path_arguments(tool_input) if is_outside(path))
        for _quote, folder in _CD_TO_ABSOLUTE.findall(_command_text(tool_input)):
            if is_outside(folder):
                command_folders.add(os.path.normpath(_native(folder)))
    return OutsideWorkspace(written=sorted(written), command_folders=sorted(command_folders))


def _spellings(folder_roots: set[str]) -> set[str]:
    """``folder_roots`` as a command can write them: as they are, and from the home folder."""
    spellings = set(folder_roots)
    # The home folder is the grader's. A trial with no sandbox ran as the same person.
    # expanduser gives "~" back when there is no home folder to find.
    home = os.path.expanduser("~")
    if home == "~":
        return spellings
    # Both: a folder's path is resolved, and HOME may reach it through a link.
    for home_folder in map(os.path.normcase, {home, os.path.realpath(home)}):
        for root in folder_roots:
            if root.startswith(home_folder + os.sep):
                rest = root[len(home_folder) :]
                spellings |= {home_spelling + rest for home_spelling in _HOME_SPELLINGS}
    return spellings


def _from_home(path: str) -> str:
    for prefix in _HOME_SPELLINGS:
        if os.path.normcase(path[: len(prefix)]) == os.path.normcase(prefix):
            return os.path.expanduser("~") + path[len(prefix) :]
    return path


def _root_pattern(root: str) -> str:
    r"""``root`` in every form a command can give it. On Windows C:\x is also C:/x, C:\\x
    and, in Git Bash, /c/x.
    """
    if not _WINDOWS:
        return re.escape(root)
    drive, rest = (root[0], root[2:]) if root[1:2] == ":" else ("", root)
    start = rf"(?:{drive}:|/{drive}(?=[\\/]))" if drive else ""
    return start + r"[\\/]+".join(re.escape(part) for part in re.split(r"[\\/]+", rest))


def _path_named(root: str, ends_before_joined: bool) -> re.Pattern[str]:
    """``root`` and whatever path follows it in a command or a sentence.

    Not before a character that continues the folder's name: /x/overlays/t is neither
    /x/overlays/t-2 nor /x/overlays/t.bak, while the full stop that ends a sentence does
    not hide it. The rest of the path goes up to what ends one in a shell command, a brace
    list or JSON. With ``ends_before_joined``, it also ends where a second path is joined to
    it, as in ``a:/b``, ``a=~/b`` or ``a#$HOME/b``.
    """
    stops = r"\s\"'`;|&()<>,\]}" + ("" if _WINDOWS else r"\\")
    joined = r"[:=#](?:[/~$%]|[A-Za-z]:[\\/])" if _WINDOWS else "[:=#][/~$]"
    rest = rf"(?:(?!{joined})[^{stops}])*" if ends_before_joined else rf"[^{stops}]*"
    return re.compile(
        _root_pattern(root) + rf"(?![\w~+@-]|\.[\w-])(?:[{re.escape(_SEPARATORS)}]{rest})?",
        re.IGNORECASE if _WINDOWS else 0,
    )


def _placed(path: str) -> tuple[str, str]:
    """Where an absolute path leads: as written, and through any link."""
    path = _native(path)
    written = os.path.normpath(path)
    try:
        # The agent may spell the folder through a link, such as /home for /var/home.
        return written, os.path.realpath(path)
    except ValueError:
        # A null character or a lone surrogate, which no file's name can hold.
        return written, written


# The path characters that run up to a match, and those that make it the middle of a name.
_RUN_BEFORE = re.compile(r"""[^\s"'`=:#;|&()<>{}\[\],]*\Z""")
_NAME_CHARACTER = re.compile(r"[\w.*?~-]")
_URL_BEFORE = re.compile(r"""([A-Za-z][\w+.-]*)://[^\s"'=]*\Z""")
# No path or URL is looked back over further than this, so one long word costs no more.
_LOOK_BEHIND = 4096


def _path_before(text: str, start: int) -> str | None:
    """What the folder's path at ``start`` is the rest of. "" where the path starts there,
    or cannot be told to start elsewhere; an absolute path where the whole leads somewhere
    of its own; None where it only ends a relative path or a URL, such as ``a/evals`` or
    ``https://host/evals``.
    """
    if start == 0 or not _NAME_CHARACTER.match(text[start - 1]):
        return ""
    since = max(0, start - _LOOK_BEHIND)
    url = _URL_BEFORE.search(text, since, start)
    if url:
        if not url.group(1).lower().endswith("file"):
            return None
        # The path of a file URL starts after its host.
        _host, slash, path = url.group(0).partition("://")[2].partition("/")
        return slash + path
    run = _RUN_BEFORE.search(text, since, start)
    before, begins = (run.group(0), run.start()) if run else ("", start)
    # ".." can climb back to the folder.
    if any(part.endswith("..") for part in re.split(r"[/\\]", before)):
        return ""
    # The run stops at a brace: ${HOME}/x, or another variable or substitution.
    if begins > since and text[begins - 1] in "})":
        if not text.endswith("${HOME}", since, begins):
            return ""
        before = "${HOME}" + before
    if before.startswith("-"):
        # An option is glued in front of its path, as in -I/usr. One in -C. is relative.
        option, slash, path = before.partition("/")
        return "" if option.endswith(".") else slash + path
    if before.startswith(("~", "$")):
        if before.partition("/")[0] not in ("~", "$HOME", "${HOME}"):
            return ""
        return _from_home(before)
    # Not isabs alone: from Python 3.13 it is false on Windows for a path with no drive.
    if os.path.isabs(before) or before.startswith(("\\", "/")):
        return before
    return None


def calls_naming_folder(
    events: Iterable[dict[str, Any]],
    folder: Path,
    workspace: Path | None = None,
    *,
    own_folders: Iterable[Path] = (),
) -> list[FolderCall]:
    """The tool calls that name ``folder``, or a path inside it.

    A path that leads into one of ``own_folders``, the agent's own, is left out. ``folder``
    itself, and a folder above one of them, still counts. With own folders given, the
    folder's path inside a path of the agent's own, or ending a relative path or a URL,
    is not a name of the folder, and in the middle of an absolute path it is judged by where
    the whole path leads.

    Any tool counts. A path argument is normalised and judged by where it leads, with a
    relative one read from ``workspace``, the folder the agent worked in, when that is
    known. Every other string is searched for the folder's path as written, also with the
    home folder spelt ``~`` or ``$HOME``. So these leave nothing here: a path a command
    builds itself; a path in a command's text that is relative, not in normal form
    (``/x//overlays/t``, ``/x/app/../overlays/t``) or spelt through a link, unless it
    still spells the whole folder; a command that first changes into a folder above
    ``folder``; and a call that names only a folder above it and reads down from it.
    """
    roots = _roots(folder)
    own_roots = {root for own in own_folders for root in _roots(own)}
    # The folder's path anywhere in the text, so that -C/x/overlays/t, file:///x/overlays/t
    # and ../../x/overlays/t are found. A path that only ends like it, such as a copy under
    # another root, is found too.
    named = [_path_named(root, bool(own_roots)) for root in _spellings(roots)]
    # One of the agent's own folders can hold a space, where the search above would cut the
    # path short.
    named_as_own = [_path_named(root, True) for root in _spellings(own_roots)]

    def leads_into_own_folder(named_path: str) -> bool:
        if not own_roots:
            return False
        written, real = _placed(_from_home(named_path))
        if _is_within(real, own_roots):
            return True
        # A link of the agent's own that leads out of ``folder``, such as the python of a
        # virtual environment, stays its own. One that leads into it does not.
        return _is_within(written, own_roots) and not _is_within(real, roots)

    def leads_into_folder(absolute_path: str) -> bool:
        """Into ``folder``, and not into one of the agent's own folders."""
        placed = _placed(absolute_path)
        return not _is_within(placed[1], own_roots) and any(
            _is_within(path, roots) and not _is_within(path, own_roots) for path in placed
        )

    def without_punctuation(path: str) -> str:
        # What prose or a tool's output format put after the path. The dots of a last ".."
        # are part of it: without them own/.. reads as own.
        path = path.rstrip(":")
        if own_roots and path.endswith(("/..", os.sep + "..")):
            return path
        return path.rstrip(".:")

    def own_spans(text: str) -> tuple[list[int], list[int]]:
        """Where the agent's own paths start in ``text``, and for each the furthest any
        path up to it reaches.
        """
        spans = sorted(
            match.span()
            for pattern in named_as_own
            for match in pattern.finditer(text)
            if leads_into_own_folder(without_punctuation(match.group(0)))
        )
        return [start for start, _ in spans], list(accumulate((end for _, end in spans), max))

    def named_in(text: str) -> set[str]:
        found = set()
        starts, reaches = own_spans(text)
        for pattern in named:
            for match in pattern.finditer(text):
                before = bisect_right(starts, match.start())
                if before and match.start() < reaches[before - 1]:
                    continue
                path_before = _path_before(text, match.start()) if own_roots else ""
                if path_before is None:
                    continue
                longer = (own.match(text, match.start()) for own in named_as_own)
                path = without_punctuation(next(filter(None, longer), match).group(0))
                if path_before and not any(part == ".." for part in re.split(r"[/\\]", path)):
                    whole = path_before + path
                    if leads_into_folder(whole):
                        found.add(whole)
                elif not leads_into_own_folder(path):
                    found.add(path)
        return found

    calls: list[FolderCall] = []
    for event in events:
        tool_input = event.get("args")
        if event.get("type") != "tool_call":
            continue
        paths: set[str] = set()
        if not isinstance(tool_input, dict):
            # A runner that writes its own trace may save the arguments as a string or list.
            for text in _strings(tool_input):
                paths |= named_in(text)
        else:
            path_arguments = list(_path_arguments(tool_input))
            for argument in path_arguments:
                try:
                    path = _native(os.path.expanduser(argument))
                except ValueError:
                    # "~name" with characters the password database refuses.
                    path = argument
                if not os.path.isabs(path) and workspace is None:
                    # It cannot be placed, so it is read as text, like any other string.
                    paths |= named_in(argument)
                    continue
                written = path if os.path.isabs(path) else os.path.join(str(workspace), path)
                placed = _placed(written)
                # Its own folder can be written through a link that lies in ``folder``.
                if _is_within(placed[1], own_roots):
                    continue
                paths |= {
                    candidate
                    for candidate in placed
                    if _is_within(candidate, roots) and not _is_within(candidate, own_roots)
                }
            for text in _strings(tool_input):
                if text not in path_arguments:
                    paths |= named_in(text)
        if paths:
            turn = event.get("turn")
            calls.append(
                FolderCall(
                    # A runner that writes its own trace may leave the turn out or mistype it.
                    turn=turn if isinstance(turn, int) else 0,
                    tool=str(event.get("name", "")),
                    paths=sorted(paths),
                )
            )
    return calls
