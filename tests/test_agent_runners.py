import os
from pathlib import Path

import pytest

from sift_eval.cli import main
from sift_eval.cross_os import command_words
from sift_eval.store import load_suite

RUNNER_SOURCES = Path(__file__).resolve().parent.parent / "snippets" / "runners"
AGENTS = ["claude", "codex", "pi", "opencode"]


def test_init_with_agents_writes_runnable_copies_and_loadable_configs(tmp_path: Path):
    suite_dir = tmp_path / "demo"
    argv = ["init", str(suite_dir)]
    for agent in ["codex", "claude", "pi", "opencode"]:
        argv += ["--agent", agent]
    assert main(argv) == 0

    suite = load_suite(suite_dir)
    assert suite.default_config == "codex"
    for agent in AGENTS:
        runner = suite_dir / "runners" / f"run-{agent}.py"
        assert not runner.is_symlink()
        assert runner.read_bytes() == (RUNNER_SOURCES / runner.name).read_bytes()
        assert os.access(runner, os.X_OK)
        assert command_words(suite.configs[agent].runner) == [str(runner.resolve())]
    # selfcheck starts no agent; 1 is its answer for the scaffold's example task.
    assert main(["selfcheck", str(suite_dir)]) == 1


@pytest.mark.parametrize("kept", ["runners/run-claude.py", "configs/claude.toml"])
def test_runner_add_overwrites_the_users_files_only_with_force(tmp_path: Path, kept: str):
    suite_dir = tmp_path / "demo"
    assert main(["init", str(suite_dir)]) == 0
    edited = suite_dir / kept
    edited.parent.mkdir(exist_ok=True)
    edited.write_text("# mine\n")
    add = ["runner", "add", "claude", str(suite_dir)]

    assert main(add) == 2
    assert edited.read_text() == "# mine\n"
    # Refused as a whole: the other file is not written either.
    assert len(list(suite_dir.glob("*/*claude*"))) == 1

    assert main([*add, "--force"]) == 0
    assert edited.read_text() != "# mine\n"
    assert load_suite(suite_dir).configs["claude"].runner
    assert load_suite(suite_dir).default_config == "default"


def test_runner_add_refuses_a_folder_that_is_no_eval_and_an_unknown_agent(tmp_path: Path):
    assert main(["runner", "add", "claude", str(tmp_path)]) == 2
    with pytest.raises(SystemExit) as refused:
        main(["runner", "add", "aider", str(tmp_path)])
    assert refused.value.code == 2
    assert list(tmp_path.iterdir()) == []
