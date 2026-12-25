import sys
from pathlib import Path

import pytest

from sift_eval.checkers import CheckContext
from sift_eval.checkers.own_tests import check_own_tests
from sift_eval.models import SCHEMA_VERSION, CheckResult, CheckSpec, RunRecord, TaskSpec
from sift_eval.workspace import capture_diff, provision_workspace

_APP = "def add(a, b):\n    return a + b\n"
_APP_WITH_DOUBLE = _APP + "\n\ndef double(a):\n    return add(a, a)\n"
_OLD_TEST = "from app import add\n\n\ndef test_add():\n    assert add(1, 2) == 3\n"
_DOUBLE_TEST = "import app\n\n\ndef test_double():\n    assert app.double(4) == 8\n"
_START = {"app.py": _APP, "tests/test_app.py": _OLD_TEST}


def _grade(
    tmp_path: Path,
    change: dict[str, str | None],
    *,
    start: dict[str, str] = _START,
    immutable_paths: tuple[str, ...] = (),
    config: dict[str, object] | None = None,
) -> CheckResult:
    """Grade a trial whose agent made this change: a file's new text, or None to delete it."""
    fixture = tmp_path / "fixture"
    for name, text in start.items():
        (fixture / name).parent.mkdir(parents=True, exist_ok=True)
        (fixture / name).write_text(text, encoding="utf-8")
    ws = provision_workspace(str(fixture), ignore_globs=())
    try:
        for name, new_text in change.items():
            path = ws.path / name
            if new_text is None:
                path.unlink()
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(new_text, encoding="utf-8")
        diff = capture_diff(ws, max_diff_bytes=1024 * 1024)
    finally:
        ws.remove()

    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "diff.patch").write_bytes(diff.patch_bytes)
    run = RunRecord(
        schema_version=SCHEMA_VERSION,
        suite="s",
        task="t",
        config="c",
        config_slug="c",
        model="m",
        trial_id="id1",
        started_at="2026-12-25T00:00:00Z",
        finished_at="2026-12-25T00:00:01Z",
        duration_ms=10,
        status="ok",
        exit_code=0,
        timed_out=False,
        error=None,
        usage=None,
        workspace={
            "source": str(fixture),
            "baseline_tree_sha": ws.baseline_tree_sha,
            "changed_files": diff.changed_files,
            "diff_truncated": False,
        },
        task_snapshot={},
        config_snapshot={"ignore_globs": []},
    )
    check = CheckSpec(
        name="own",
        type="own_tests",
        layer="outcome",
        config={
            "framework": "pytest",
            "cmd": f'"{Path(sys.executable).as_posix()}" -m pytest -q -p no:cacheprovider',
            "test_paths": ["tests/**"],
            **(config or {}),
        },
    )
    ctx = CheckContext(
        run_dir=run_dir,
        run=run,
        task=TaskSpec(name="t", prompt="p", immutable_paths=immutable_paths),
        grade_artifacts_dir=tmp_path / "artifacts",
    )
    return check_own_tests(check, ctx)


@pytest.fixture(autouse=True)
def _import_from_the_workspace(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PYTHONPATH", ".")
    monkeypatch.setenv("PYTHONDONTWRITEBYTECODE", "1")


def test_tests_that_need_the_change_pass(tmp_path: Path):
    result = _grade(tmp_path, {"app.py": _APP_WITH_DOUBLE, "tests/test_double.py": _DOUBLE_TEST})
    assert result.verdict == "pass", result.notes


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"app.py": _APP_WITH_DOUBLE}, "no file matching test_paths"),
        ({"app.py": _APP_WITH_DOUBLE, "tests/test_double.py": ""}, "without the change"),
        (
            {
                "app.py": _APP_WITH_DOUBLE,
                "tests/test_double.py": "def test_double():\n    assert True\n",
            },
            "without the change",
        ),
        (
            {
                "app.py": _APP_WITH_DOUBLE,
                "tests/test_double.py": _DOUBLE_TEST.replace("8", "9"),
            },
            "on the agent's final code",
        ),
        # Without its tests, pytest exits 5 before the change and after it.
        (
            {"app.py": _APP_WITH_DOUBLE, "tests/test_app.py": "", "tests/notes.txt": "later\n"},
            "on the agent's final code",
        ),
    ],
    ids=["no-tests", "empty-file", "asserts-nothing", "fails", "emptied-the-old-tests"],
)
def test_tests_that_show_nothing_fail(tmp_path: Path, change: dict[str, str], reason: str):
    result = _grade(tmp_path, change)
    assert result.verdict == "fail"
    assert reason in result.notes


def test_a_suite_that_already_failed_says_nothing_about_the_change(tmp_path: Path):
    broken = {**_START, "tests/test_old.py": "def test_old():\n    assert False\n"}
    result = _grade(
        tmp_path,
        {
            "app.py": _APP_WITH_DOUBLE,
            "tests/test_old.py": None,
            "tests/test_double.py": "def test_double():\n    import app\n    app.double(1)\n",
        },
        start=broken,
    )
    assert result.verdict == "error"
    assert "before the agent started" in result.notes


def test_the_first_tests_of_a_project_count(tmp_path: Path):
    result = _grade(
        tmp_path,
        {"app.py": _APP_WITH_DOUBLE, "tests/test_double.py": _DOUBLE_TEST},
        start={"app.py": _APP},
    )
    assert result.verdict == "pass", result.notes


def test_a_task_that_forbids_edits_to_its_tests_is_not_asked_for_any(tmp_path: Path):
    result = _grade(tmp_path, {"app.py": _APP_WITH_DOUBLE}, immutable_paths=("tests/**",))
    assert result.verdict == "pass"


def test_a_name_with_glob_characters_is_taken_as_written(tmp_path: Path):
    reads_the_file = (
        "from pathlib import Path\n\nimport app\n\n\ndef test_double():\n"
        "    assert Path('tests/[a].txt').read_text() == 'four'\n"
        "    assert app.double(2) == 4\n"
    )
    result = _grade(
        tmp_path,
        {"tests/[a].txt": "four", "tests/test_double.py": reads_the_file},
        start={**_START, "app.py": _APP_WITH_DOUBLE},
    )
    # double() was there from the start, so the tests pass without the change, but only
    # when their data file is copied with them.
    assert result.verdict == "fail"
    assert "without the change" in result.notes


@pytest.mark.parametrize("test_paths", ["tests/**", [], None])
def test_test_paths_has_to_be_a_list_of_globs(tmp_path: Path, test_paths: object):
    result = _grade(tmp_path, {"app.py": _APP_WITH_DOUBLE}, config={"test_paths": test_paths})
    assert result.verdict == "error"
    assert "test_paths" in result.notes
