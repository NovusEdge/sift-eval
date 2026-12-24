"""A command that cannot run: one line, a JSON error under --json, and exit 2 or 3."""

import json
import os
import subprocess
import sys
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
        ["report"],
        ["run"],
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
    assert suite.name in error["message"]
    assert len(err.strip().splitlines()) == 1


def test_a_file_that_does_not_parse_is_named(suite, capsys):
    (suite / "tasks" / "example.toml").write_text("this is = = not toml\n")

    code, out, err = _run(capsys, ["report", str(suite), "--json"])

    error = json.loads(out)["error"]
    assert (code, error["kind"]) == (2, "invalid")
    assert "example.toml" in error["message"]
    assert len(err.strip().splitlines()) == 1


def test_a_file_in_another_encoding_is_named(suite, capsys):
    (suite / "tasks" / "example.toml").write_bytes('name = "caf\xe9"\nprompt = "p"\n'.encode("latin-1"))

    code, out, _ = _run(capsys, ["report", str(suite), "--json"])

    error = json.loads(out)["error"]
    assert (code, error["kind"]) == (2, "invalid")
    assert "example.toml" in error["message"]


def test_a_saved_trial_that_does_not_parse_is_named(suite, capsys):
    assert main(["run", str(suite)]) == 0
    capsys.readouterr()
    (run_json,) = (suite / "runs").rglob("run.json")
    run_json.write_text(run_json.read_text()[:30])

    code, out, _ = _run(capsys, ["report", str(suite), "--json"])

    error = json.loads(out)["error"]
    assert (code, error["kind"]) == (2, "invalid")
    assert str(run_json) in error["message"]


def test_a_decisions_file_that_cannot_be_used_is_named(suite, capsys):
    (suite / "decisions").mkdir(exist_ok=True)
    (suite / "decisions" / "default.toml").write_text("this is = = not toml\n")

    code, out, _ = _run(capsys, ["report", str(suite), "--undecided", "--json"])

    error = json.loads(out)["error"]
    assert (code, error["kind"]) == (2, "invalid")
    assert "default.toml" in error["message"]


def test_what_the_operating_system_refuses_is_not_called_a_bug(tmp_path, capsys):
    in_the_way = tmp_path / "orders"
    in_the_way.write_text("a file where the eval folder should go\n")

    code, _, err = _run(capsys, ["init", str(in_the_way)])

    assert code == 2
    assert "Traceback" not in err and err.startswith("sift init: ")


def test_a_reader_that_closes_the_pipe_ends_the_command_quietly(suite):
    read_end, write_end = os.pipe()
    os.close(read_end)
    try:
        done = subprocess.run(
            [sys.executable, "-m", "sift_eval.cli", "report", str(suite), "--json"],
            stdout=write_end,
            stderr=subprocess.PIPE,
            text=True,
            timeout=60,
        )
    finally:
        os.close(write_end)

    assert (done.returncode, done.stderr) == (141, "")


@pytest.mark.parametrize(
    ("command", "argv", "named"),
    [
        ("init", ["init", "{dir}/new", "--agent", "claude", "--template", "python-agent"], "coding-agent"),
        ("runner", ["runner", "add", "claude", "{dir}/nowhere"], "eval.toml"),
        ("runner", ["runner", "add", "claude", "{dir}/orders"], "--force"),
    ],
)
def test_init_and_runner_add_report_like_the_other_commands(command, argv, named, suite, capsys):
    argv = [part.format(dir=suite.parent) for part in argv]
    if named == "--force":
        assert main(argv) == 0
        capsys.readouterr()

    code, _, err = _run(capsys, argv)

    assert code == 2
    assert err.startswith(f"sift {command}: ") and named in err
    assert len(err.strip().splitlines()) == 1


def test_compare_reads_trials_from_another_folder(suite, tmp_path, capsys):
    (suite / "configs" / "other.toml").write_text('name = "other"\nrunner = "echo"\n')
    elsewhere = tmp_path / "elsewhere"
    assert main(["run", str(suite), "-c", "default", "-c", "other", "--runs-dir", str(elsewhere)]) == 0
    capsys.readouterr()
    argv = ["compare", str(suite), "--config-a", "default", "--config-b", "other", "--json"]

    # A judge that cannot be reached: the pair is made and left unjudged.
    code, out, _ = _run(
        capsys, [*argv, "--runs-dir", str(elsewhere), "--endpoint", "http://127.0.0.1:1"]
    )

    saved = {path.parent.name for path in elsewhere.rglob("run.json")}
    (pair,) = json.loads(out)["pairs"]
    assert {pair["trial_a"], pair["trial_b"]} == saved
    assert code == 1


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
