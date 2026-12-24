"""A command that cannot run: one line, a JSON error under --json, and exit 2 or 3."""

import json
from pathlib import Path

import pytest

from sift_eval.cli import main


def _run(capsys, argv: list[str]) -> tuple[int, str, str]:
    code = main(argv)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


@pytest.fixture
def suite(tmp_path: Path, capsys) -> Path:
    path = tmp_path / "orders"
    assert main(["init", str(path)]) == 0
    capsys.readouterr()
    return path


@pytest.mark.parametrize(
    "argv",
    [
        ["run"],
        ["grade"],
        ["report"],
        ["selfcheck"],
        ["gate"],
        ["compare", "--config-a", "a", "--config-b", "b"],
    ],
)
def test_a_missing_eval_is_exit_2_with_one_line_and_a_json_error(argv, tmp_path, capsys):
    missing = str(tmp_path / "nowhere")
    command, *options = argv

    code, out, err = _run(capsys, [command, missing, *options, "--json"])

    assert code == 2
    error = json.loads(out)["error"]
    assert error["kind"] == "not_found" and missing in error["message"]
    assert err.startswith(f"sift {command}: ") and missing in err
    assert len(err.strip().splitlines()) == 1

    # Without --json nothing goes to stdout, and the line is the same.
    code, out, plain_err = _run(capsys, [command, missing, *options])
    assert (code, out, plain_err) == (2, "", err)


def test_a_trial_folder_with_no_run_json_is_exit_2(tmp_path, capsys):
    code, out, err = _run(capsys, ["inspect", str(tmp_path), "--json"])

    assert code == 2
    assert json.loads(out)["error"]["kind"] == "not_found"
    assert err.startswith("sift inspect: ")


@pytest.mark.parametrize(
    "options",
    [
        ["run", "-t", "nope"],
        ["run", "-c", "nope"],
        ["run", "-g", "nope"],
        ["grade", "-g", "nope"],
        ["selfcheck", "-t", "nope"],
        ["selfcheck", "-c", "nope"],
    ],
)
def test_an_unknown_name_is_the_callers_mistake(options, suite, capsys):
    command, *flags = options

    code, out, err = _run(capsys, [command, str(suite), *flags, "--json"])

    error = json.loads(out)["error"]
    assert (code, error["kind"]) == (2, "unknown_name")
    assert "nope" in error["message"]
    assert len(err.strip().splitlines()) == 1


def test_a_file_that_does_not_parse_is_named(suite, capsys):
    (suite / "tasks" / "example.toml").write_text("this is = = not toml\n")

    code, out, err = _run(capsys, ["report", str(suite), "--json"])

    error = json.loads(out)["error"]
    assert (code, error["kind"]) == (2, "invalid")
    assert "example.toml" in error["message"]
    assert len(err.strip().splitlines()) == 1


def test_a_usage_mistake_a_command_finds_itself_is_reported_the_same_way(suite, capsys):
    code, out, err = _run(capsys, ["report", str(suite), "--undecided", "--md", "--json"])

    assert (code, json.loads(out)["error"]["kind"]) == (2, "invalid")
    assert err.startswith("sift report: ")


def test_a_failure_inside_sift_is_exit_3_with_its_traceback(suite, capsys, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("the report builder broke")

    monkeypatch.setattr("sift_eval.cli.build_report", broken)

    code, out, err = _run(capsys, ["report", str(suite), "--json"])

    error = json.loads(out)["error"]
    assert (code, error["kind"]) == (3, "internal")
    assert "the report builder broke" in error["message"]
    assert "Traceback" in err and err.strip().splitlines()[-1].startswith("sift report: ")


def test_sift_debug_shows_the_traceback_of_an_input_error(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("SIFT_DEBUG", "1")

    code, _, err = _run(capsys, ["report", str(tmp_path / "nowhere")])

    assert code == 2
    assert "Traceback" in err and err.strip().splitlines()[-1].startswith("sift report: ")
