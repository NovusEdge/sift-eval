"""What Windows does differently with command lines and with folders."""

from __future__ import annotations

import os
import re
import shlex
import shutil
import stat
import sys
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path

IS_WINDOWS = os.name == "nt"
# stat.IO_REPARSE_TAG_MOUNT_POINT, which Python has on Windows only.
_JUNCTION_TAG = 0xA0000003

# Quoted text and an escaped quote, space or backslash mean the same on every system, so
# that an eval's commands do. Any other backslash is matched outside the group.
_BACKSLASH_IN_A_PATH = re.compile(
    r"""('[^']*'|"(?:\\.|[^"\\])*"|\\[\s"'\\])|\\""", re.DOTALL
)


def command_words(command: str, *, windows: bool = IS_WINDOWS) -> list[str]:
    r"""`shlex.split`, which on Windows also keeps the backslashes of `C:\tools\run.exe`.

    Raises ValueError where `shlex.split` does.
    """
    if windows:
        command = _BACKSLASH_IN_A_PATH.sub(lambda found: found[1] or r"\\", command)
    return shlex.split(command)


def is_given_as_path(program: str, *, windows: bool = IS_WINDOWS) -> bool:
    """False for a bare name, which is looked up on PATH."""
    return "/" in program or (windows and "\\" in program)


def is_folder_itself(status: os.stat_result) -> bool:
    """Whether an `os.lstat` is of a folder, and not of a link to one.

    The mode of a Windows junction is a folder's. Unlike a symbolic link, any user can
    make one.
    """
    is_junction = getattr(status, "st_reparse_tag", 0) == _JUNCTION_TAG
    return stat.S_ISDIR(status.st_mode) and not is_junction


def remove_folder(folder: Path, *, ignore_errors: bool = False) -> None:
    """`shutil.rmtree`, which on Windows leaves every read-only file where it is.

    Git makes each file under `.git/objects` read-only, so no workspace was removed whole.
    """
    if not IS_WINDOWS:
        shutil.rmtree(folder, ignore_errors=ignore_errors)
        return

    def clear_and_retry(remove: Callable[[str], object], path: str, _error: object) -> None:
        if remove in (os.unlink, os.rmdir):
            with suppress(OSError):
                os.chmod(path, stat.S_IWRITE)
                remove(path)
                return
        if not ignore_errors:
            # rmtree calls this while it handles its own error, and that one goes on.
            raise  # noqa: PLE0704

    if sys.version_info >= (3, 12):
        shutil.rmtree(folder, onexc=clear_and_retry)
    else:
        shutil.rmtree(folder, onerror=clear_and_retry)
