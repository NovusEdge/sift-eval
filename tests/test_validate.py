"""`sift validate`: every problem in an eval's files, found without starting a trial."""

import json
import subprocess
from pathlib import Path

import pytest

from sift_eval.cli import main


def _validate(capsys, suite: Path) -> tuple[int, dict]:
    code = main(["validate", str(suite), "--json"])
    return code, json.loads(capsys.readouterr().out)


def _errors_by_file(result: dict) -> dict[str, str]:
    return {p["file"]: p["message"] for p in result["problems"] if p["severity"] == "error"}


@pytest.fixture
def suite(tmp_path: Path, capsys) -> Path:
    path = tmp_path / "orders"
    assert main(["init", str(path)]) == 0
    capsys.readouterr()
    return path


def _append(path: Path, text: str) -> None:
    path.write_text(path.read_text() + text)


@pytest.mark.parametrize("template", ["coding-agent", "python-agent"])
def test_a_fresh_eval_has_no_problems(template, tmp_path: Path, capsys):
    suite = tmp_path / "orders"
    assert main(["init", str(suite), "--template", template]) == 0
    capsys.readouterr()

    assert _validate(capsys, suite) == (0, {"ok": True, "problems": []})


def test_every_bad_file_is_reported_not_only_the_first(suite: Path, capsys):
    (suite / "tasks" / "broken.toml").write_text("this is = = not toml\n")
    _append(suite / "configs" / "default.toml", 'sandbx = "../sandboxes/docker.py"\n')
    grader = suite / "graders" / "default.toml"
    grader.write_text(grader.read_text().replace("anti_cheat = true", "anti_cheet = true"))

    code, result = _validate(capsys, suite)

    assert (code, result["ok"]) == (1, False)
    errors = _errors_by_file(result)
    assert set(errors) == {"tasks/broken.toml", "configs/default.toml", "graders/default.toml"}
    # Loading ignores the misspelt key, and the agent would then run with no sandbox.
    assert "'sandbx'" in errors["configs/default.toml"]
    assert "'sandbox'" in errors["configs/default.toml"]
    assert "anti_cheet" in errors["graders/default.toml"]
    # Without --json: the same exit code, and the file leads its line.
    assert main(["validate", str(suite)]) == 1
    assert "tasks/broken.toml: " in capsys.readouterr().out


def test_a_task_rows_file_that_is_not_utf_8_is_reported_with_the_rest(suite: Path, capsys):
    (suite / "tasks" / "rows.jsonl").write_bytes(b'{"name": "a", "prompt": "\xff"}\n')
    (suite / "tasks" / "broken.toml").write_text("this is = = not toml\n")

    code, result = _validate(capsys, suite)

    assert code == 1
    assert set(_errors_by_file(result)) == {"tasks/rows.jsonl", "tasks/broken.toml"}


def test_a_number_too_large_to_use_is_the_files_error(suite: Path, capsys):
    _append(suite / "configs" / "default.toml", "max_diff_bytes = inf\n")

    code, result = _validate(capsys, suite)

    assert code == 1
    assert set(_errors_by_file(result)) == {"configs/default.toml"}


def test_a_path_that_is_not_there_is_an_error(suite: Path, capsys):
    _append(
        suite / "tasks" / "example.toml",
        'workspace = "../missing-repo"\noverlay = "../missing-hidden"\n',
    )
    (suite / "run.py").write_text("print('done')\n")  # there, and not executable
    (suite / "configs" / "plain.toml").write_text(
        'name = "plain"\nrunner = "../run.py"\nsandbox = "../no-sandbox.py"\n'
    )
    _append(
        suite / "graders" / "default.toml",
        '\n[[checks]]\nname = "script"\ntype = "exec"\ncmd = "../no-script.py"\n',
    )

    code, result = _validate(capsys, suite)

    assert code == 1
    errors = [p for p in result["problems"] if p["severity"] == "error"]
    named = {
        (p["file"], name)
        for p in errors
        for name in ("missing-repo", "missing-hidden", "run.py", "no-sandbox.py", "no-script.py")
        if name in p["message"]
    }
    assert named == {
        ("tasks/example.toml", "missing-repo"),
        ("tasks/example.toml", "missing-hidden"),
        ("configs/plain.toml", "run.py"),
        ("configs/plain.toml", "no-sandbox.py"),
        ("graders/default.toml", "no-script.py"),
    }


def test_a_workspace_ref_must_be_in_the_repository(suite: Path, tmp_path: Path, capsys):
    repo = tmp_path / "repo"
    repo.mkdir()
    identity = ["-c", "user.email=a@b.c", "-c", "user.name=a", "-c", "commit.gpgsign=false"]
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(
        ["git", *identity, "commit", "-q", "--allow-empty", "-m", "start"], cwd=repo, check=True
    )
    task = suite / "tasks" / "example.toml"
    without_workspace = task.read_text()

    task.write_text(without_workspace + 'workspace = "../../repo@no-such-ref"\n')
    code, result = _validate(capsys, suite)
    assert code == 1
    assert "no-such-ref" in _errors_by_file(result)["tasks/example.toml"]

    task.write_text(without_workspace + 'workspace = "../../repo@HEAD"\n')
    assert _validate(capsys, suite) == (0, {"ok": True, "problems": []})


def test_names_must_be_unique_and_the_defaults_must_exist(suite: Path, capsys):
    copy = suite / "tasks" / "copy.toml"
    copy.write_text('name = "example-task"\nprompt = "p"\n')
    code, result = _validate(capsys, suite)
    assert code == 1
    assert "example-task" in " ".join(_errors_by_file(result).values())
    copy.unlink()

    eval_toml = suite / "eval.toml"
    eval_toml.write_text(
        eval_toml.read_text().replace('default_grader = "default"', 'default_grader = "strict"')
    )
    code, result = _validate(capsys, suite)
    assert code == 1
    assert "'strict'" in _errors_by_file(result)["eval.toml"]


def test_what_may_be_meant_is_a_warning_and_does_not_fail(suite: Path, capsys):
    (suite / "hidden").mkdir()
    _append(suite / "tasks" / "example.toml", 'overlay = "../hidden"\n')
    (suite / "graders" / "default.toml").write_text(
        'name = "default"\n\n[[checks]]\nname = "diff_guard"\ntype = "diff_guard"\nrequired = true\n'
    )
    (suite / "decisions").mkdir()
    (suite / "decisions" / "default.toml").write_text(
        '[[decisions]]\nbehaviour = "tool:delete_order"\ncheck = "removed_check"\n'
    )

    code, result = _validate(capsys, suite)

    assert (code, result["ok"]) == (0, True)
    assert {p["severity"] for p in result["problems"]} == {"warning"}
    by_file = {p["file"]: p["message"] for p in result["problems"]}
    assert "overlay_guard" in by_file["graders/default.toml"]
    assert "removed_check" in by_file["decisions/default.toml"]


def test_an_eval_inside_a_tasks_workspace_is_warned_about(tmp_path: Path, capsys):
    suite = tmp_path / "repo" / "evals"
    assert main(["init", str(suite)]) == 0
    capsys.readouterr()
    _append(suite / "tasks" / "example.toml", 'workspace = "../.."\n')

    code, result = _validate(capsys, suite)

    (problem,) = result["problems"]
    assert (code, problem["severity"], problem["file"]) == (0, "warning", "tasks/example.toml")


def test_a_folder_with_no_eval_is_the_callers_mistake(tmp_path: Path, capsys):
    assert main(["validate", str(tmp_path), "--json"]) == 2
    assert json.loads(capsys.readouterr().out)["error"]["kind"] == "not_found"
