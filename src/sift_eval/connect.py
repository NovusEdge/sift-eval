"""`sift connect`: register `sift mcp` with the coding agents a person has, for every project.

Each program is asked through its own command, so that sift writes no other program's
configuration file and need not know its format.
"""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import sys
from collections.abc import Sequence

_NAME = "sift"
# What each program is given to register a server for the person, in every project. The
# server's own command follows. Claude Code has to be told the scope; Codex and opencode
# keep one list per person.
_ADD: dict[str, tuple[str, ...]] = {
    "claude": ("mcp", "add", "--scope", "user", _NAME, "--"),
    "codex": ("mcp", "add", _NAME, "--"),
    "opencode": ("mcp", "add", _NAME, "--"),
}
# Claude Code keeps an entry it already has, which can be an older one that names a folder.
# Codex and opencode write over theirs.
_REMOVE_FIRST: dict[str, tuple[str, ...]] = {
    "claude": ("mcp", "remove", "--scope", "user", _NAME),
}
_SECS = 60

PROGRAMS = tuple(_ADD)


def installed_programs() -> list[str]:
    return [program for program in PROGRAMS if shutil.which(program)]


def sift_command() -> str:
    """sift by its full path: a client starts its servers and commands with a PATH of its
    own, which need not hold the folder sift is installed in."""
    return shutil.which("sift") or sys.argv[0]


def command_line(argv: Sequence[str]) -> str:
    """The command as a person, or an agent's shell tool, would type it on this system."""
    return subprocess.list2cmdline(argv) if os.name == "nt" else shlex.join(argv)


def _server_command() -> list[str]:
    return [sift_command(), "mcp"]


def _run(command: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=_SECS,
        check=False,
    )


def register(program: str) -> str | None:
    """Register the server with one program. Gives what went wrong, or None."""
    found = shutil.which(program)
    if found is None:
        return "not found on PATH"
    try:
        if program in _REMOVE_FIRST:
            # Fails when there is no entry, which is the usual case.
            _run([found, *_REMOVE_FIRST[program]])
        done = _run([found, *_ADD[program], *_server_command()])
    except (OSError, subprocess.TimeoutExpired) as exc:
        return str(exc)
    if done.returncode == 0:
        return None
    said = (done.stderr or done.stdout).strip().splitlines()
    return said[-1] if said else f"`{program} mcp add` ended with exit code {done.returncode}"
