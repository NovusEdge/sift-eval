"""`sift guide`, and the copy `sift init` leaves in a new eval folder."""

import os
import re
import shlex
from pathlib import Path

import pytest

from sift_eval import __version__
from sift_eval.cli import build_parser, guide_text, main


def test_init_leaves_the_text_that_guide_prints(tmp_path: Path, capsys):
    assert main(["guide"]) == 0
    printed = capsys.readouterr().out

    assert main(["init", str(tmp_path / "orders")]) == 0
    written = (tmp_path / "orders" / "AGENTS.md").read_text(encoding="utf-8")
    first_line, _, rest = written.partition("\n")

    assert rest.strip() == printed.strip()
    # The copy says which version wrote it and where the current text is.
    assert __version__ in first_line and "sift guide" in first_line


def test_every_command_the_guide_shows_is_one_sift_accepts():
    commands = re.findall(r"`(sift [^`]+)`", guide_text())

    assert len(commands) >= 6
    for command in commands:
        # parse_args exits on a command or a flag that sift does not have.
        build_parser().parse_args(shlex.split(command.replace("<folder>", "evals"))[1:])


@pytest.mark.parametrize("flags", [[], ["--force"]])
def test_init_does_not_write_through_a_link_to_a_missing_file(tmp_path: Path, flags, capsys):
    folder = tmp_path / "evals"
    folder.mkdir()
    target = tmp_path / "elsewhere.md"
    try:
        os.symlink(target, folder / "AGENTS.md")
    except OSError:
        pytest.skip("this system does not let the test make a link")

    assert main(["init", str(folder), *flags]) == 0

    assert (folder / "AGENTS.md").is_symlink()
    assert not target.exists()


def test_init_keeps_an_agents_file_it_did_not_write(tmp_path: Path, capsys):
    mine = tmp_path / "mine"
    mine.mkdir()
    notes = "# Notes from the café\n".encode("cp1252")
    (mine / "AGENTS.md").write_bytes(notes)
    assert main(["init", str(mine), "--force"]) == 0
    assert (mine / "AGENTS.md").read_bytes() == notes

    # Its own copy is refreshed by --force and left alone without it.
    sifts = tmp_path / "sifts"
    assert main(["init", str(sifts)]) == 0
    agents_file = sifts / "AGENTS.md"
    written = agents_file.read_text(encoding="utf-8")
    agents_file.write_text(written + "a line from an older sift\n", encoding="utf-8")
    assert main(["init", str(sifts)]) == 0
    assert agents_file.read_text(encoding="utf-8").endswith("a line from an older sift\n")
    assert main(["init", str(sifts), "--force"]) == 0
    assert agents_file.read_text(encoding="utf-8") == written
