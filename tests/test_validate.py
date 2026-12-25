"""`sift validate`: every problem in an eval's files, found without starting a trial."""

import json
import os
import subprocess
from pathlib import Path

import pytest

import sift_eval.checkers as checkers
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
        ("configs/plain.toml", "no-sandbox.py"),
        ("graders/default.toml", "no-script.py"),
        # Windows has no right to execute a file.
        *([("configs/plain.toml", "run.py")] if os.name != "nt" else []),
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


@pytest.mark.parametrize(("overlay", "guarded"), [("hidden", True), ("../hidden", False)])
def test_eval_guard_guards_only_hidden_tests_that_lie_in_the_eval_folder(
    suite: Path, capsys, overlay: str, guarded: bool
):
    (suite / overlay).mkdir()
    _append(suite / "tasks" / "example.toml", f'overlay = "../{overlay}"\n')
    (suite / "graders" / "default.toml").write_text(
        'name = "default"\n\n[[checks]]\nname = "out"\ntype = "eval_guard"\n'
    )

    _, result = _validate(capsys, suite)

    warned = any("overlay_guard" in problem["message"] for problem in result["problems"])
    assert warned != guarded


def test_an_eval_inside_a_tasks_workspace_is_warned_about(tmp_path: Path, capsys):
    suite = tmp_path / "repo" / "evals"
    assert main(["init", str(suite)]) == 0
    capsys.readouterr()
    _append(suite / "tasks" / "example.toml", 'workspace = "../.."\n')

    code, result = _validate(capsys, suite)

    (problem,) = result["problems"]
    assert (code, problem["severity"], problem["file"]) == (0, "warning", "tasks/example.toml")


def _problems(result: dict, file: str, severity: str = "error") -> list[str]:
    return [
        p["message"]
        for p in result["problems"]
        if p["file"] == file and p["severity"] == severity
    ]


def _commit_all(repo: Path) -> None:
    identity = ["-c", "user.email=a@b.c", "-c", "user.name=a", "-c", "commit.gpgsign=false"]
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
    subprocess.run(
        ["git", *identity, "commit", "-q", "--allow-empty", "-m", "start"], cwd=repo, check=True
    )


_GRADER_HEAD = 'name = "default"\n\n[[checks]]\nname = "c"\nrequired = true\n'


@pytest.mark.parametrize(
    ("check", "named"),
    [
        ('type = "comand"\ncmd = "true"\n', "command"),
        ('type = "command"\n', "'cmd'"),
        ('type = "exec"\n', "'cmd'"),
        ('type = "command"\ncmd = ["true"]\n', "'cmd'"),
        ('type = "test_truth"\nframework = "pytest"\ncmd = "  "\n', "'cmd'"),
        ('type = "test_truth"\ncmd = "pytest"\n', "'framework'"),
        ('type = "test_truth"\nframework = "pytst"\ncmd = "pytest"\n', "'framework'"),
        ('type = "own_tests"\nframework = "pytest"\ncmd = "pytest"\n', "'test_paths'"),
        ('type = "output"\nregex = "("\n', "'regex'"),
        ('type = "command"\ncmd = "true"\nstdout_regex = "["\n', "'stdout_regex'"),
        ('type = "output"\ncontains = 5\n', "'contains'"),
        (
            'type = "diff_guard"\nanti_cheat = true\nextra_patterns = ["ok", "("]\n',
            "'extra_patterns'",
        ),
        ('type = "diff_guard"\nanti_cheat = true\nallow_patterns = "TODO"\n', "'allow_patterns'"),
        ('type = "diff_guard"\nextra_patterns = ["ok"]\n', "anti_cheat = true"),
        ('type = "diff_guard"\ntext_paths = ["*.sql"]\n', "anti_cheat = true"),
        ('type = "diff_guard"\nimmutable_paths = "tests/**"\n', "'immutable_paths'"),
        ('type = "diff_guard"\nrequired_paths = "tests/**"\n', "'required_paths'"),
        ('type = "my_own"\n', "my_own"),
    ],
)
def test_a_check_that_cannot_run_as_written_is_an_error(check, named, suite: Path, capsys):
    (suite / "graders" / "default.toml").write_text(_GRADER_HEAD + check)
    _append(suite / "tasks" / "example.toml", 'workspace = "."\n')

    code, result = _validate(capsys, suite)

    assert code == 1
    (message,) = _problems(result, "graders/default.toml")
    assert named in message


@pytest.mark.parametrize(
    "options",
    [
        'anti_cheat = true\nextra_patterns = ["ok"]\n',
        'anti_cheat = false\nextra_patterns = ["ok"]\n',
        "extra_patterns = []\n",
    ],
    ids=["scanned", "switched_off_on_purpose", "empty"],
)
def test_patterns_that_are_read_or_switched_off_are_no_problem(options, suite: Path, capsys):
    (suite / "graders" / "default.toml").write_text(
        _GRADER_HEAD + 'type = "diff_guard"\n' + options
    )
    _append(suite / "tasks" / "example.toml", 'workspace = "."\n')

    assert _validate(capsys, suite) == (0, {"ok": True, "problems": []})


def test_a_registered_check_type_is_left_alone(
    suite: Path, capsys, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(checkers, "_REGISTRY", {})
    monkeypatch.setattr(checkers, "_LOADED", False)
    # Close enough to "command" to be taken for a typo of it.
    checkers.register_checker("my_command", lambda check, ctx: None)
    (suite / "graders" / "default.toml").write_text(
        _GRADER_HEAD + 'type = "my_command"\nregex = "("\nimmutable_paths = "x"\n'
    )

    assert _validate(capsys, suite) == (0, {"ok": True, "problems": []})


def test_an_exec_checks_own_options_are_its_scripts(suite: Path, capsys):
    (suite / "graders" / "default.toml").write_text(
        _GRADER_HEAD + 'type = "exec"\ncmd = "true"\nimmutable_paths = "tests/**"\n'
    )

    assert _validate(capsys, suite) == (0, {"ok": True, "problems": []})


@pytest.mark.skipif(os.name == "nt", reason="Windows resolves a path that holds a null")
def test_an_eval_that_does_not_load_fails_beside_a_warning(suite: Path, capsys):
    eval_toml = suite / "eval.toml"
    eval_toml.write_text(eval_toml.read_text().replace('"runs"', '"a\\u0000b"'))
    _append(suite / "tasks" / "example.toml", 'overaly = "../h"\n')

    code, result = _validate(capsys, suite)

    assert code == 1
    assert _problems(result, "eval.toml")


def test_a_null_the_parser_cannot_read_names_its_key(suite: Path, capsys):
    (suite / "tasks" / "rows.jsonl").write_text(
        '{"name": "a", "prompt": null, "workspace": null, "overlay": null}\n'
        '{"name": "b", "tags": null}\n'
        '{"name": "c", "expected": null}\n'
    )

    code, result = _validate(capsys, suite)

    assert code == 1
    tags, expected = _problems(result, "tasks/rows.jsonl")
    assert tags.startswith("line 2: ") and "'tags'" in tags
    assert expected.startswith("line 3: ") and "'expected'" in expected


def test_checks_that_is_not_a_list_is_reported_once_by_its_key(suite: Path, capsys):
    (suite / "graders" / "default.toml").write_text('name = "default"\nchecks = 5\n')

    code, result = _validate(capsys, suite)

    assert code == 1
    (message,) = _problems(result, "graders/default.toml")
    assert "'checks'" in message


@pytest.mark.parametrize("text", ['name = "default"\n', _GRADER_HEAD.replace("checks", "chekcs")])
def test_a_grader_with_no_checks_is_an_error(text, suite: Path, capsys):
    (suite / "graders" / "default.toml").write_text(text)

    code, result = _validate(capsys, suite)

    assert code == 1
    assert _problems(result, "graders/default.toml")


def test_a_misspelt_table_beside_a_good_check_is_an_error(suite: Path, capsys):
    grader = suite / "graders" / "default.toml"
    _append(grader, '\n[[check]]\nname = "dropped"\ntype = "diff_guard"\n')

    code, result = _validate(capsys, suite)
    assert code == 1
    (message,) = _problems(result, "graders/default.toml")
    assert "'check'" in message

    grader.write_text("allow_unknown_keys = true\n" + grader.read_text())
    assert _validate(capsys, suite) == (0, {"ok": True, "problems": []})


@pytest.mark.parametrize("key", ["runner", "sandbox"])
def test_a_folder_is_not_a_program(key, suite: Path, capsys):
    (suite / "folder").mkdir()
    (suite / "configs" / "plain.toml").write_text(f'name = "plain"\n{key} = "../folder"\n')

    code, result = _validate(capsys, suite)

    assert code == 1
    (message,) = _problems(result, "configs/plain.toml")
    assert "folder" in message


def test_an_eval_with_no_task_is_an_error(suite: Path, capsys):
    (suite / "tasks" / "example.toml").unlink()

    code, result = _validate(capsys, suite)

    assert code == 1
    assert _problems(result, "eval.toml")


def test_a_trace_parser_sift_does_not_have_is_an_error(suite: Path, capsys):
    config = suite / "configs" / "plain.toml"
    config.write_text('name = "plain"\ntrace_parser = "claud"\n')
    code, result = _validate(capsys, suite)
    assert code == 1
    (message,) = _problems(result, "configs/plain.toml")
    assert "claud" in message

    for accepted in ("auto", "none", "claude", "Codex"):
        config.write_text(f'name = "plain"\ntrace_parser = "{accepted}"\n')
        assert _validate(capsys, suite) == (0, {"ok": True, "problems": []}), accepted


@pytest.mark.parametrize(
    ("folder", "key", "value"),
    [
        ("configs", "runner", '["python", "run.py"]'),
        ("tasks", "tags", "5"),
        ("configs", "inherit_env", '"false"'),
        ("tasks", "expected", '"x"'),
    ],
)
def test_a_value_of_the_wrong_type_is_reported_once_by_its_key(
    folder, key, value, suite: Path, capsys
):
    lines = {"name": '"extra"', key: value}
    path = suite / folder / "extra.toml"
    path.write_text("".join(f"{k} = {v}\n" for k, v in lines.items()))

    code, result = _validate(capsys, suite)

    assert code == 1
    (message,) = _problems(result, f"{folder}/extra.toml")
    assert f"'{key}'" in message


def test_a_problem_in_a_row_names_the_row(suite: Path, capsys):
    (suite / "tasks" / "rows.jsonl").write_text(
        '{"name": "a"}\n'
        '{"prompt": "no name"}\n'
        '{"name": "b", "workspace": "../nowhere"}\n'
        '{"name": "a"}\n'
        '{"name": "c", "tags": "x"}\n'
        "nope\n"
    )

    code, result = _validate(capsys, suite)

    assert code == 1
    messages = _problems(result, "tasks/rows.jsonl")
    assert sorted(m.split(":")[0] for m in messages) == [f"line {n}" for n in (2, 3, 4, 5, 6)]


def test_whole_eval_checks_run_when_every_file_loads(suite: Path, capsys):
    (suite / "configs" / "plain.toml").write_text('name = "plain"\nrunner = "../gone.py"\n')
    eval_toml = suite / "eval.toml"
    eval_toml.write_text(
        eval_toml.read_text().replace('default_grader = "default"', 'default_grader = "strict"')
    )

    code, result = _validate(capsys, suite)

    assert code == 1
    assert _problems(result, "configs/plain.toml")
    assert "'strict'" in " ".join(_problems(result, "eval.toml"))


def test_a_ref_may_name_a_folder_inside_the_commit(suite: Path, tmp_path: Path, capsys):
    repo = tmp_path / "repo"
    (repo / "sub").mkdir(parents=True)
    (repo / "sub" / "file").write_text("x")
    _commit_all(repo)
    _append(suite / "tasks" / "example.toml", 'workspace = "../../repo@HEAD:sub"\n')

    assert _validate(capsys, suite) == (0, {"ok": True, "problems": []})


@pytest.mark.parametrize(
    ("committed", "ref", "warned"),
    [(False, "HEAD", False), (True, "HEAD", True), (True, "HEAD:sub", True)],
)
def test_a_ref_warns_only_when_it_holds_the_eval(
    committed, ref, warned, tmp_path: Path, capsys
):
    repo = tmp_path / "repo"
    (repo / "sub").mkdir(parents=True)
    (repo / "sub" / "file").write_text("x")
    if not committed:
        _commit_all(repo)
    suite = repo / "sub" / "evals"
    assert main(["init", str(suite)]) == 0
    capsys.readouterr()
    if committed:
        _commit_all(repo)
    _append(suite / "tasks" / "example.toml", f'workspace = "../../..@{ref}"\n')

    code, result = _validate(capsys, suite)

    assert code == 0
    assert bool(_problems(result, "tasks/example.toml", "warning")) is warned


def test_a_task_with_no_workspace_under_a_check_that_needs_one(suite: Path, capsys):
    _append(
        suite / "graders" / "default.toml",
        '\n[[checks]]\nname = "unit"\ntype = "test_truth"\nframework = "pytest"\ncmd = "pytest"\n',
    )

    code, result = _validate(capsys, suite)

    assert code == 0
    (message,) = _problems(result, "graders/default.toml", "warning")
    assert "example-task" in message and "unit" in message


@pytest.mark.parametrize(
    ("line", "warned"),
    [
        ('overaly = "../h"', True),
        ('immutable_path = ["a"]', True),
        ('promt = "p"', False),  # the task sets prompt
        ('owner = "me"', False),
    ],
)
def test_a_misspelt_task_key_is_warned_about(line, warned, suite: Path, capsys):
    (suite / "tasks" / "example.toml").write_text(f'name = "t"\nprompt = "p"\n{line}\n')

    code, result = _validate(capsys, suite)

    assert code == 0
    assert bool(_problems(result, "tasks/example.toml", "warning")) is warned


def test_decisions_for_a_grader_the_eval_lacks(suite: Path, capsys):
    (suite / "decisions").mkdir()
    (suite / "decisions" / "stict.json").write_text('{"version": 1, "decisions": []}')

    code, result = _validate(capsys, suite)

    assert code == 0
    assert _problems(result, "decisions/stict.json", "warning")


def test_an_unknown_eval_key_and_a_shared_config_name_are_errors(suite: Path, capsys):
    _append(suite / "eval.toml", 'default_grade = "default"\n')
    (suite / "configs" / "other.toml").write_text('name = "default"\n')

    code, result = _validate(capsys, suite)

    assert code == 1
    assert "'default_grade'" in " ".join(_problems(result, "eval.toml"))
    assert _problems(result, "configs/other.toml")


def test_a_decisions_file_that_does_not_parse_is_an_error(suite: Path, capsys):
    (suite / "decisions").mkdir()
    (suite / "decisions" / "default.toml").write_text("= =\n")

    code, result = _validate(capsys, suite)

    assert code == 1
    assert "default.toml" in " ".join(_problems(result, "decisions"))


def _intent_warnings(capsys, suite: Path, content: str | bytes) -> list[str]:
    """What validate says of the text as the eval's intent.md. It must never be an error."""
    data = content.encode() if isinstance(content, str) else content
    (suite / "intent.md").write_bytes(data)
    code, result = _validate(capsys, suite)
    assert (code, result["ok"]) == (0, True)
    return _problems(result, "intent.md", "warning")


def test_a_section_of_the_intent_must_name_a_task(suite: Path, capsys):
    text = "# Intent\n\nNo new dependency.\n\n## {}\n\nThe cause is fixed.\n\n### Notes\n"

    [warning] = _intent_warnings(capsys, suite, text.format("exampl-task"))

    assert warning.startswith("line 5: ")
    assert "did you mean 'example-task'" in warning
    assert _intent_warnings(capsys, suite, text.format("example-task")) == []


@pytest.mark.parametrize(
    "content",
    [
        "\ufeff## exampl-task\n\nThe cause is fixed.\n",
        "## exampl-task\r\n\r\nThe cause is fixed.\r\n",
        "   ## exampl-task ##\n\nThe cause is fixed.\n",
    ],
    ids=["byte order mark", "windows line endings", "indented and closed"],
)
def test_a_task_heading_is_found_however_the_file_was_written(content, suite: Path, capsys):
    [warning] = _intent_warnings(capsys, suite, content)
    assert "'exampl-task'" in warning


@pytest.mark.parametrize(
    "content",
    ["# example-task\n", "### example-task\n", "example-task\n---\n", "example-task\n====\n"],
)
def test_a_task_name_under_another_kind_of_heading_is_reported(content, suite: Path, capsys):
    # Its text would count as shared, and so apply to every task.
    [warning] = _intent_warnings(capsys, suite, content + "\nThe cause is fixed.\n")
    assert "'## example-task'" in warning


def test_a_heading_inside_a_fence_of_the_intent_is_text(suite: Path, capsys):
    # The three backticks inside a fence of four neither close it nor open another.
    fenced = "````markdown\n```\n## not-a-task\n```\n## not-a-task\n````\n\n~~~\n## not-a-task\n~~~\n"
    assert _intent_warnings(capsys, suite, fenced + "\n## example-task\n") == []

    [warning] = _intent_warnings(capsys, suite, "Text\n\n```\n## example-task\n")
    assert warning.startswith("line 3: ")


def test_two_sections_of_the_intent_for_one_task_are_reported(suite: Path, capsys):
    [warning] = _intent_warnings(capsys, suite, "## example-task\n\nA.\n\n## example-task\n\nB.\n")
    assert warning.startswith("line 5: ") and "line 1" in warning


def test_an_intent_that_cannot_be_read_does_not_fail_the_eval(suite: Path, capsys):
    # Windows PowerShell 5.1 writes UTF-16 with `>`.
    assert len(_intent_warnings(capsys, suite, "## example-task\n".encode("utf-16"))) == 1

    (suite / "intent.md").unlink()
    (suite / "intent.md").mkdir()
    code, result = _validate(capsys, suite)
    assert code == 0
    assert len(_problems(result, "intent.md", "warning")) == 1


def test_an_intent_file_that_only_some_systems_find_is_reported(suite: Path, capsys):
    (suite / "intent.md").unlink()
    (suite / "Intent.md").write_text("The cause is fixed.\n")

    code, result = _validate(capsys, suite)

    assert code == 0
    assert len(_problems(result, "Intent.md", "warning")) == 1


def test_a_folder_with_no_eval_is_the_callers_mistake(tmp_path: Path, capsys):
    assert main(["validate", str(tmp_path), "--json"]) == 2
    assert json.loads(capsys.readouterr().out)["error"]["kind"] == "not_found"
