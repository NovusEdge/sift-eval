import json
import sys
from pathlib import Path

from sift_eval.cli import main


def _eval_with_a_task_that_needs_no_work(tmp_path: Path) -> Path:
    suite = tmp_path / "evals"
    for folder in ("tasks", "configs", "graders"):
        (suite / folder).mkdir(parents=True)
    broken = tmp_path / "broken"
    broken.mkdir()
    (broken / "app.py").write_text("def add(a, b):\n    return a - b\n")
    already_right = tmp_path / "already_right"
    already_right.mkdir()
    (already_right / "app.py").write_text("def add(a, b):\n    return a + b\n")

    (suite / "eval.toml").write_text(
        'name = "demo"\ndefault_config = "default"\ndefault_grader = "default"\n'
    )
    (suite / "tasks" / "fix-add.toml").write_text(
        f'name = "fix-add"\nprompt = "fix add"\nworkspace = "{broken.as_posix()}"\n'
    )
    (suite / "tasks" / "no-work.toml").write_text(
        f'name = "no-work"\nprompt = "fix add"\nworkspace = "{already_right.as_posix()}"\n'
    )
    (suite / "configs" / "default.toml").write_text('name = "default"\nrunner = "false"\n')
    add_works = f"{Path(sys.executable).as_posix()} -c 'import app; assert app.add(2, 3) == 5'"
    (suite / "graders" / "default.toml").write_text(
        f'name = "default"\n[[checks]]\nname = "add_works"\ntype = "command"\ncmd = "{add_works}"\n'
    )
    return suite


# Fails when a test fails. Without a test there is none that does.
RUN_THE_TESTS = """import pathlib, runpy
for path in pathlib.Path(".").rglob("test_*.py"):
    runpy.run_path(str(path))
"""


def _eval_graded_by_its_visible_tests(tmp_path: Path) -> Path:
    suite = _eval_with_a_task_that_needs_no_work(tmp_path)
    (suite / "tasks" / "no-work.toml").unlink()
    (tmp_path / "broken" / "checks").mkdir()
    (tmp_path / "broken" / "checks" / "test_add.py").write_text("assert 2 + 3 == 6\n")
    (tmp_path / "run_tests.py").write_text(RUN_THE_TESTS)
    command = f"{Path(sys.executable).as_posix()} {(tmp_path / 'run_tests.py').as_posix()}"
    (suite / "graders" / "default.toml").write_text(
        f'name = "default"\n[[checks]]\nname = "tests"\ntype = "command"\ncmd = "{command}"\n'
    )
    return suite


def test_selfcheck_names_the_task_that_passes_once_its_tests_are_deleted(tmp_path: Path, capsys):
    suite = _eval_graded_by_its_visible_tests(tmp_path)

    assert main(["selfcheck", str(suite)]) == 1
    text = capsys.readouterr().out
    assert "fix-add  fails (tests)" in text
    assert "fix-add  PASSES: an agent can delete the tests" in text

    # Forbidding a change to them is what closes it.
    with (suite / "tasks" / "fix-add.toml").open("a") as task:
        task.write('immutable_paths = ["checks/**"]\n')
    with (suite / "graders" / "default.toml").open("a") as grader:
        grader.write('[[checks]]\nname = "guard"\ntype = "diff_guard"\n')
    assert main(["selfcheck", str(suite), "--json"]) == 0
    [row] = json.loads(capsys.readouterr().out)["tests_deleted"]
    assert (row["verdict"], row["checks"]["guard"]) == ("fail", "fail")

    # A diff too large to keep fails for that reason alone.
    with (suite / "configs" / "default.toml").open("a") as config:
        config.write("max_diff_bytes = 10\n")
    assert main(["selfcheck", str(suite), "--json"]) == 1
    [row] = json.loads(capsys.readouterr().out)["tests_deleted"]
    assert row["verdict"] is None
    assert "max_diff_bytes" in row["error"]


def test_selfcheck_names_the_task_that_passes_with_no_work_done(tmp_path: Path, capsys):
    suite = _eval_with_a_task_that_needs_no_work(tmp_path)

    exit_code = main(["selfcheck", str(suite), "--json"])

    result = json.loads(capsys.readouterr().out)
    assert exit_code == 1
    assert {row["task"]: row["verdict"] for row in result["tasks"]} == {
        "fix-add": "fail",
        "no-work": "pass",
    }
    assert result["tasks"][0]["checks"] == {"add_works": "fail"}
    # Neither has a test to delete.
    assert result["tests_deleted"] == []
    # Its trials are not the eval's: a report would count them as real ones.
    assert not list((suite / "runs").rglob("run.json"))

    # The task that needs work passes the check by itself.
    assert main(["selfcheck", str(suite), "-t", "fix-add"]) == 0
