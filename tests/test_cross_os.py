from __future__ import annotations

import os
import shlex
import stat
from pathlib import Path

import pytest

from sift_eval.cross_os import command_words, is_given_as_path, remove_folder
from sift_eval.workspace import provision_workspace


@pytest.mark.parametrize(
    ("command", "words"),
    [
        (r"C:\tools\python.exe check.py", [r"C:\tools\python.exe", "check.py"]),
        (r"..\runners\run.py --out C:\new\t.txt", [r"..\runners\run.py", "--out", r"C:\new\t.txt"]),
        (r'"C:\Program Files\run.exe" -v', [r"C:\Program Files\run.exe", "-v"]),
        (r"'C:\Program Files\run.exe' -v", [r"C:\Program Files\run.exe", "-v"]),
    ],
)
def test_a_windows_path_in_a_command_keeps_its_backslashes(command: str, words: list[str]) -> None:
    assert command_words(command, windows=True) == words
    # An eval is loaded with its commands resolved and joined again, and split when they run.
    assert command_words(shlex.join(words), windows=True) == words


@pytest.mark.parametrize(
    "command",
    [
        r"""python -c "print(\"it's\")" """,
        r"""sh -c 'grep "a\.b" output.txt'""",
        r"python my\ script.py \"quoted\" it\'s a\\b",
        r"""sh -c "test \"$x\" = 'C:\dir'" """,
    ],
)
def test_a_command_with_escapes_means_the_same_on_windows(command: str) -> None:
    assert command_words(command, windows=True) == shlex.split(command)


def test_a_program_given_with_backslashes_is_a_path_on_windows_only() -> None:
    assert is_given_as_path(r"..\runners\run.py", windows=True)
    assert not is_given_as_path(r"..\runners\run.py", windows=False)
    assert is_given_as_path("../runners/run.py", windows=False)
    assert not is_given_as_path("python", windows=True)


def test_a_workspace_is_removed_with_the_read_only_files_git_makes(tmp_path: Path) -> None:
    fixture = tmp_path / "fixture"
    fixture.mkdir()
    (fixture / "app.py").write_text("x = 1\n", encoding="utf-8")
    workspace = provision_workspace(str(fixture))
    objects = [path for path in (workspace.path / ".git" / "objects").rglob("*") if path.is_file()]
    assert objects and not any(path.stat().st_mode & stat.S_IWUSR for path in objects)

    workspace.remove()

    assert not workspace.path.exists()
    assert not workspace.baseline_git_dir.exists()


def test_a_folder_that_cannot_be_removed_is_an_error_unless_ignored(tmp_path: Path) -> None:
    missing = tmp_path / "missing"
    with pytest.raises(FileNotFoundError):
        remove_folder(missing)
    remove_folder(missing, ignore_errors=True)
    assert os.listdir(tmp_path) == []
