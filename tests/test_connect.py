"""`sift connect`: sift's server registered with the agent programs on PATH."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from small_eval import make_eval
from stand_ins import add_program
from test_remembered_folders import _own_config_folder  # noqa: F401

from sift_eval.cli import main
from sift_eval.remembered_folders import remembered_folders

# Writes what it was started with, and fails where the test asks it to.
RECORDS_ITS_CALL = (
    "import json, os, sys\n"
    "name = os.path.basename(sys.argv[0]).split('.')[0]\n"
    "with open(os.environ['CALLS'], 'a', encoding='utf-8') as calls:\n"
    "    calls.write(json.dumps([name, *sys.argv[1:]]) + '\\n')\n"
    "if name == os.environ.get('REFUSES') and 'add' in sys.argv:\n"
    "    print('the config file is read-only', file=sys.stderr)\n"
    "    sys.exit(1)\n"
)


@pytest.fixture
def programs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A PATH with nothing but stand-ins, so that no real agent's configuration is touched."""
    folder = tmp_path / "bin"
    for name in ("claude", "codex", "sift"):
        add_program(folder, name, RECORDS_ITS_CALL)
    system = [os.path.join(os.environ["SystemRoot"], "System32")] if os.name == "nt" else []
    monkeypatch.setenv("PATH", os.pathsep.join([str(folder), *system]))
    monkeypatch.setenv("CALLS", str(tmp_path / "calls.jsonl"))
    return folder


def _calls(tmp_path: Path) -> list[list[str]]:
    lines = (tmp_path / "calls.jsonl").read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines]


def test_connect_registers_the_server_with_each_program_found_and_remembers_the_folder(
    tmp_path: Path,
    programs: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    evals = make_eval(tmp_path / "evals" / "orders").parent
    monkeypatch.chdir(evals)

    assert main(["connect"]) == 0

    removed, to_claude, to_codex = _calls(tmp_path)
    assert removed == ["claude", "mcp", "remove", "--scope", "user", "sift"]
    *claude_add, sift, mcp = to_claude
    assert claude_add == ["claude", "mcp", "add", "--scope", "user", "sift", "--"]
    # By its full path, and nothing after `mcp`: the remembered folders are what it serves.
    assert (Path(sift).parent, Path(sift).stem.lower(), mcp) == (programs, "sift", "mcp")
    assert to_codex == ["codex", "mcp", "add", "sift", "--", sift, "mcp"]
    assert remembered_folders() == [evals.resolve()]
    said = capsys.readouterr().out
    assert "claude: connected" in said and "codex: connected" in said
    assert "opencode" not in said


def test_connect_says_which_program_it_could_not_register_with(
    tmp_path: Path,
    programs: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("REFUSES", "codex")

    assert main(["connect", "claude", "codex", "opencode"]) == 1
    captured = capsys.readouterr()
    assert "claude: connected" in captured.out
    assert "codex: not connected: the config file is read-only" in captured.err
    assert "opencode: not connected: not found on PATH" in captured.err
    # Nothing here holds an eval, so the person is told that no folder is remembered.
    assert "sift folders add" in captured.out

    assert main(["connect", "vim"]) == 2


def test_connect_remembers_the_folder_it_is_given(
    tmp_path: Path, programs: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    evals = make_eval(tmp_path / "evals" / "orders").parent
    monkeypatch.chdir(tmp_path)

    assert main(["connect", "claude", "--evals", str(evals)]) == 0
    assert main(["connect", "claude", "--evals", str(evals)]) == 0
    assert remembered_folders() == [evals.resolve()]
