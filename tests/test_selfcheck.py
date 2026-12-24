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
        f'name = "fix-add"\nprompt = "fix add"\nworkspace = "{broken}"\n'
    )
    (suite / "tasks" / "no-work.toml").write_text(
        f'name = "no-work"\nprompt = "fix add"\nworkspace = "{already_right}"\n'
    )
    (suite / "configs" / "default.toml").write_text('name = "default"\nrunner = "false"\n')
    add_works = f"{sys.executable} -c 'import app; assert app.add(2, 3) == 5'"
    (suite / "graders" / "default.toml").write_text(
        f'name = "default"\n[[checks]]\nname = "add_works"\ntype = "command"\ncmd = "{add_works}"\n'
    )
    return suite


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
    # Its trials are not the eval's: a report would count them as real ones.
    assert not (suite / "runs").exists()

    # The task that needs work passes the check by itself.
    assert main(["selfcheck", str(suite), "-t", "fix-add"]) == 0

    assert main(["selfcheck", str(suite), "-c", "no-such-config"]) == 2
    assert main(["selfcheck", str(suite), "-t", "no-such-task"]) == 2
