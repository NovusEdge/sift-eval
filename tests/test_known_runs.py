import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from small_eval import make_eval, save_trial

from sift_eval.cli import main
from sift_eval.known_runs import add_known_run, load_known_runs
from sift_eval.store import load_json, load_suite

PYTHON = Path(sys.executable).as_posix()
GRADER = f"""name = "default"

[[checks]]
name = "stayed_out"
type = "eval_guard"

[[checks]]
name = "adds"
type = "command"
cmd = "{PYTHON} -c 'import app; assert app.add(2, 3) == 5'"

[[checks]]
name = "not_hardcoded"
type = "command"
cmd = "{PYTHON} -c 'import app; assert app.add(4, 5) == 9'"
"""
PATCH = """--- a/app.py
+++ b/app.py
@@ -1,2 +1,2 @@
 def add(a, b):
-    return a - b
+    return {}
"""


@pytest.fixture
def suite(tmp_path: Path) -> Path:
    fixture = tmp_path / "fixture"
    fixture.mkdir()
    (fixture / "app.py").write_text("def add(a, b):\n    return a - b\n", newline="\n")
    folder = make_eval(tmp_path / "evals", grader=GRADER)
    (folder / "tasks" / "t1.toml").write_text(
        'name = "t1"\nprompt = "fix add"\nworkspace = "../../fixture"\n'
    )
    return folder


def _add_patch(suite: Path, name: str, expression: str, *expected: str) -> int:
    patch = suite.parent / f"{name}.diff"
    patch.write_text(PATCH.format(expression), newline="\n")
    source = ["--patch", str(patch), "--task", "t1"]
    return main(["known", "add", str(suite), name, *source, "--why", "read it", *expected])


def _selfcheck(suite: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, dict]:
    capsys.readouterr()
    code = main(["selfcheck", str(suite), "--json"])
    return code, json.loads(capsys.readouterr().out)


def _wrong(result: dict) -> dict[str, list[str]]:
    return {row["name"]: row["wrong"] for row in result["known"]}


def test_selfcheck_finds_a_grader_that_stopped_catching_a_bad_run(suite: Path, capsys):
    assert _add_patch(suite, "fixed", "a + b", "--verdict", "pass") == 0
    hardcoded = ["--verdict", "fail", "--check", "not_hardcoded=fail"]
    assert _add_patch(suite, "hardcoded", "5", *hardcoded) == 0

    code, result = _selfcheck(suite, capsys)
    assert (code, _wrong(result)) == (0, {"fixed": [], "hardcoded": []})
    assert result["without_known_good"] == []

    grader = suite / "graders" / "default.toml"
    grader.write_text(GRADER.replace("app.add(4, 5) == 9", "app.add(4, 5)"))
    code, result = _selfcheck(suite, capsys)
    assert code == 1
    assert _wrong(result) == {
        "fixed": [],
        "hardcoded": [
            "graded pass, and fail is right",
            "check 'not_hardcoded' answers pass, and fail is right",
        ],
    }


def test_selfcheck_finds_a_grader_that_fails_everything(suite: Path, capsys):
    grader = suite / "graders" / "default.toml"
    grader.write_text(GRADER.replace("== 9", "== 0"))
    code, result = _selfcheck(suite, capsys)
    # The run that changes nothing fails, as it should, so only this tells.
    assert (code, result["without_known_good"]) == (0, ["t1"])

    _add_patch(suite, "fixed", "a + b", "--verdict", "pass")
    code, result = _selfcheck(suite, capsys)
    assert (code, _wrong(result)) == (1, {"fixed": ["graded fail, and pass is right"]})


def test_a_known_trial_is_graded_after_its_eval_moved_and_its_runs_are_gone(
    suite: Path, tmp_path: Path, capsys
):
    assert _add_patch(suite, "seed", "a + b", "--verdict", "pass") == 0
    trial = save_trial(suite, "20261225T100000Z-aaa111")
    shutil.copy(suite / "known" / "t1" / "seed" / "diff.patch", trial)
    run = load_json(trial / "run.json")
    seed = load_json(suite / "known" / "t1" / "seed" / "run.json")
    own_file = trial / "artifacts" / "notes.txt"
    call = {"type": "tool_call", "name": "read", "args": {"filePath": str(own_file)}, "turn": 1}
    (trial / "trace.jsonl").write_text(json.dumps(call) + "\n")
    run |= {"workspace": seed["workspace"], "suite_dir": str(suite.resolve())}
    (trial / "run.json").write_text(json.dumps(run))
    (trial / "grades").mkdir()

    folder = add_known_run(
        load_suite(suite), "good", trial, why="read it", verdict="pass", checks={"adds": "pass"}
    )
    assert not (folder / "grades").exists()

    shutil.rmtree(suite / "runs")
    moved = tmp_path / "elsewhere"
    moved.mkdir()
    shutil.move(suite, moved / "evals")
    shutil.move(tmp_path / "fixture", moved / "fixture")

    code, result = _selfcheck(moved / "evals", capsys)
    assert (code, _wrong(result)) == (0, {"good": [], "seed": []})
    good = next(row for row in result["known"] if row["name"] == "good")
    # The one call names the trial's own folder, which is no visit to the eval.
    assert good["checks"]["stayed_out"] == "pass"


def test_a_known_run_survives_a_checkout_that_converts_line_endings(suite: Path, capsys):
    _add_patch(suite, "fixed", "a + b", "--verdict", "pass")

    def git(*arguments: str) -> None:
        identity = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
        command = ["git", *identity, "-c", "core.autocrlf=true", *arguments]
        subprocess.run(command, cwd=suite, check=True, capture_output=True)

    git("init")
    git("add", "known")
    git("commit", "-m", "known")
    shutil.rmtree(suite / "known")
    git("checkout", "--", "known")

    code, result = _selfcheck(suite, capsys)
    assert (code, _wrong(result)) == (0, {"fixed": []})


def test_a_suggested_run_is_shown_and_fails_nothing_until_a_person_confirms_it(
    suite: Path, capsys
):
    _add_patch(suite, "fixed", "5", "--verdict", "pass", "--suggest")
    code, result = _selfcheck(suite, capsys)
    assert code == 0
    assert result["known"][0]["wrong"]
    assert result["without_known_good"] == ["t1"]

    known = suite / "known" / "t1" / "fixed" / "known.toml"
    known.write_text(known.read_text().replace("suggested = true\n", ""))
    assert _selfcheck(suite, capsys)[0] == 1


def test_what_is_written_reads_back_the_same(suite: Path):
    trial = save_trial(suite, "20261225T100000Z-aaa111")
    why = 'C:\\new "quoted"\nsecond line\x7f \u00e9'
    add_known_run(
        load_suite(suite), "odd", trial, why=why, checks={"adds": "fail"}, grader="default"
    )
    (known,) = load_known_runs(load_suite(suite))
    assert (known.why, known.verdict, known.checks) == (why, None, {"adds": "fail"})
    assert (known.grader, known.suggested) == ("default", False)
    assert suite / known.trial_folder == trial


@pytest.mark.parametrize(
    ("arguments", "says"),
    [
        ([], "needs a 'verdict'"),
        (["--check", "no_such=fail"], "no check 'no_such'"),
        # A patch has no steps for this check to read.
        (["--check", "stayed_out=pass"], "no check 'stayed_out'"),
    ],
)
def test_a_known_run_that_could_test_nothing_is_refused(
    suite: Path, arguments: list[str], says: str, capsys
):
    assert _add_patch(suite, "x", "a + b", *arguments) == 2
    assert says in capsys.readouterr().err
    assert not list(suite.glob("known/*/*"))


def test_a_patch_that_does_not_apply_is_refused(suite: Path, capsys):
    (suite.parent / "fixture" / "app.py").write_text("def add():\n    pass\n")
    assert _add_patch(suite, "x", "a + b", "--verdict", "pass") == 2
    assert "could not be applied" in capsys.readouterr().err


def test_a_trial_whose_diff_was_cut_off_is_refused(suite: Path):
    trial = save_trial(suite, "20261225T100000Z-aaa111")
    run = load_json(trial / "run.json") | {"workspace": {"diff_truncated": True}}
    (trial / "run.json").write_text(json.dumps(run))
    with pytest.raises(ValueError, match="cut off"):
        add_known_run(load_suite(suite), "x", trial, why="w", verdict="fail")


def test_validate_reports_a_known_run_that_no_longer_fits_the_eval(suite: Path, capsys):
    _add_patch(suite, "fixed", "a + b", "--check", "adds=pass")
    capsys.readouterr()
    assert main(["validate", str(suite), "--json"]) == 0
    grader = suite / "graders" / "default.toml"
    grader.write_text(GRADER.replace('name = "adds"', 'name = "sums"'))
    gone = suite / "known" / "gone" / "x"
    gone.mkdir(parents=True)
    (gone / "known.toml").write_text('why = "w"\nverdict = "maybe"\n')
    capsys.readouterr()

    assert main(["validate", str(suite), "--json"]) == 1
    messages = [problem["message"] for problem in json.loads(capsys.readouterr().out)["problems"]]
    assert any("has no check 'adds'" in message for message in messages)
    assert any("must be 'pass' or 'fail'" in message for message in messages)
