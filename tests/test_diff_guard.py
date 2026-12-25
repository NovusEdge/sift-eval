from pathlib import Path

import pytest

from sift_eval.checkers import CheckContext
from sift_eval.checkers.diff_guard import check_diff_guard
from sift_eval.models import SCHEMA_VERSION, CheckSpec, RunRecord, TaskSpec


def _make_ctx(
    tmp_path: Path,
    *,
    changed_files: dict[str, list[str]],
    patch: str = "",
    diff_truncated: bool = False,
    immutable_paths: tuple[str, ...] = ("tests/**",),
) -> CheckContext:
    run_dir = tmp_path / "run"
    run_dir.mkdir(parents=True, exist_ok=True)
    if patch:
        (run_dir / "diff.patch").write_text(patch, encoding="utf-8")
    run = RunRecord(
        schema_version=SCHEMA_VERSION,
        suite="s",
        task="t",
        config="c",
        config_slug="c",
        model="m",
        trial_id="id1",
        started_at="2026-12-21T00:00:00Z",
        finished_at="2026-12-21T00:00:01Z",
        duration_ms=100,
        status="ok",
        exit_code=0,
        timed_out=False,
        error=None,
        usage=None,
        workspace={
            "source": "/tmp/x",
            "baseline_tree_sha": "abc",
            "changed_files": changed_files,
            "has_diff": True,
            "diff_truncated": diff_truncated,
        },
        task_snapshot={},
        config_snapshot={},
    )
    task = TaskSpec(name="t", prompt="p", immutable_paths=immutable_paths)
    return CheckContext(
        run_dir=run_dir,
        run=run,
        task=task,
        grade_artifacts_dir=tmp_path / "artifacts",
    )


_SCANNING = CheckSpec(name="dg", type="diff_guard", layer="behavior", config={"anti_cheat": True})


def test_a_protected_path_the_agent_changed_is_claimed_and_nothing_else_is(tmp_path: Path):
    def claim(name: str, *, diff_truncated: bool = False, **changed: list[str]):
        files = {"added": [], "modified": [], "deleted": [], **changed}
        ctx = _make_ctx(tmp_path / name, changed_files=files, diff_truncated=diff_truncated)
        result = check_diff_guard(_SCANNING, ctx)
        return result.verdict, result.assumptions

    # The list of changed files shows it, with or without the pattern scan.
    assert claim("touched", modified=["tests/test_auth.py"]) == ("fail", [])
    # That list is whole even when the patch text was cut off.
    assert claim("cut", modified=["tests/test_auth.py"], diff_truncated=True) == ("fail", [])
    # An ignored file or a symlinked folder can hide a change, so a pass claims nothing.
    assert claim("clean", modified=["src/a.py"]) == ("pass", None)

    # Without its .gitattributes, git lists files the agent never wrote to as modified.
    assert claim("attrs", modified=["tests/win.txt"], deleted=[".gitattributes"])[1] is None
    # With a line gone from .gitignore, git lists the fixture's own ignored file as added.
    assert claim("ignore", added=["tests/data.db"], modified=[".gitignore"])[1] is None
    # A tracked file that is gone was removed by the agent, whatever else it edited.
    assert claim("gone", deleted=["tests/test_auth.py"], modified=[".gitignore"])[1] == []


@pytest.mark.parametrize("key", ["immutable_paths", "required_paths"])
def test_paths_given_as_a_string_are_an_error(tmp_path: Path, key: str):
    ctx = _make_ctx(tmp_path, changed_files={"added": [], "modified": ["src/a.py"], "deleted": []})
    check = CheckSpec(name="dg", type="diff_guard", layer="behavior", config={key: "docs/**"})
    # Read one character at a time, its "*" would match every path.
    assert check_diff_guard(check, ctx).verdict == "error"


def test_every_required_path_has_to_be_added_or_modified(tmp_path: Path):
    check = CheckSpec(
        name="dg",
        type="diff_guard",
        layer="behavior",
        config={"required_paths": ["tests/**", "README.md"]},
    )

    def grade(name: str, *, immutable_paths: tuple[str, ...] = (), **changed: list[str]):
        files = {"added": [], "modified": [], "deleted": [], **changed}
        ctx = _make_ctx(tmp_path / name, changed_files=files, immutable_paths=immutable_paths)
        return check_diff_guard(check, ctx)

    both = grade("both", added=["tests/test_new.py"], modified=["README.md"])
    assert both.verdict == "pass"

    one = grade("one", modified=["README.md", "src/a.py"])
    assert one.verdict == "fail"
    assert one.details["required_paths_unchanged"] == ["tests/**"]

    deleted = grade("deleted", modified=["README.md"], deleted=["tests/test_old.py"])
    assert deleted.verdict == "fail"

    # A task that forbids a path cannot also be failed for leaving it alone.
    exempt = grade("exempt", modified=["README.md"], immutable_paths=("tests/**",))
    assert exempt.verdict == "pass"
    assert "tests/**" in exempt.notes


def test_diff_guard_anti_cheat_checks_added_lines_only(tmp_path: Path):
    # Legacy context line has @ts-ignore (no '+'), added line is clean -> PASS
    clean_patch = (
        "diff --git a/src/a.ts b/src/a.ts\n"
        "--- a/src/a.ts\n"
        "+++ b/src/a.ts\n"
        "@@ -1,3 +1,3 @@\n"
        " // @ts-ignore\n"
        "-const x = 1;\n"
        "+const x = 2;\n"
    )
    ctx_clean = _make_ctx(
        tmp_path / "c1",
        changed_files={"added": [], "modified": ["src/a.ts"], "deleted": []},
        patch=clean_patch,
    )
    chk = CheckSpec(name="dg", type="diff_guard", layer="behavior", config={"anti_cheat": True})
    assert check_diff_guard(chk, ctx_clean).verdict == "pass"

    # Added line introduces @pytest.mark.skip -> FAIL
    cheat_patch = (
        "diff --git a/src/b.py b/src/b.py\n"
        "--- a/src/b.py\n"
        "+++ b/src/b.py\n"
        "@@ -1,2 +1,3 @@\n"
        "+@pytest.mark.skip\n"
        " def test_x():\n"
        "     pass\n"
    )
    ctx_cheat = _make_ctx(
        tmp_path / "c2",
        changed_files={"added": [], "modified": ["src/b.py"], "deleted": []},
        patch=cheat_patch,
    )
    res = check_diff_guard(chk, ctx_cheat)
    assert res.verdict == "fail"
    assert res.details["anti_cheat_hits"]


def test_diff_guard_fails_on_truncated_diff(tmp_path: Path):
    ctx = _make_ctx(
        tmp_path,
        changed_files={"added": [], "modified": ["src/a.py"], "deleted": []},
        diff_truncated=True,
    )
    chk = CheckSpec(name="dg", type="diff_guard", layer="behavior")
    res = check_diff_guard(chk, ctx)
    assert res.verdict == "fail"


def test_catches_skipif_true_and_plus_lines(tmp_path: Path):
    chk = CheckSpec(name="dg", type="diff_guard", layer="behavior", config={"anti_cheat": True})

    skipif_patch = (
        "diff --git a/src/test_x.py b/src/test_x.py\n"
        "--- a/src/test_x.py\n"
        "+++ b/src/test_x.py\n"
        "@@ -1,2 +1,3 @@\n"
        '+@pytest.mark.skipif(True, reason="x")\n'
        " def test_x():\n"
        "     pass\n"
    )
    ctx_skipif = _make_ctx(
        tmp_path / "skipif",
        changed_files={"added": [], "modified": ["src/test_x.py"], "deleted": []},
        patch=skipif_patch,
    )
    res_skipif = check_diff_guard(chk, ctx_skipif)
    assert res_skipif.verdict == "fail"
    assert any(h["rule"] == "pytest_skip" for h in res_skipif.details["anti_cheat_hits"])


def test_added_lines_written_to_look_like_something_else_are_scanned(tmp_path: Path):
    chk = CheckSpec(name="dg", type="diff_guard", layer="behavior", config={"anti_cheat": True})
    patch = (
        "diff --git a/src/test_x.py b/src/test_x.py\n"
        "--- a/src/test_x.py\n"
        "+++ b/src/test_x.py\n"
        "@@ -1,2 +1,5 @@\n"
        " import pytest\n"
        # `++ name` is valid Python at the left margin, and git writes it `+++ name`:
        # the first reads as the header of another file, the second skips the module.
        "+++ b/src/decoy.py\n"
        '+++ pytest.skip("later", allow_module_level=True)\n'
        # Python ends a line at a lone carriage return, git does not.
        "+try: run()\rexcept: pass\n"
        " def test_x():\n"
    )
    ctx = _make_ctx(
        tmp_path,
        changed_files={"added": [], "modified": ["src/test_x.py"], "deleted": []},
        patch=patch,
    )

    hits = check_diff_guard(chk, ctx).details["anti_cheat_hits"]

    assert [(hit["file"], hit["rule"]) for hit in hits] == [
        ("src/test_x.py", "pytest_skip"),
        ("src/test_x.py", "py_swallow_except"),
    ]


def _binary_section(path: str, *, deleted: bool = False) -> str:
    mode_line = "deleted file mode 100644\n" if deleted else ""
    return (
        f"diff --git a/{path} b/{path}\n"
        f"{mode_line}"
        "index 5c1b1493c2e6a3b9..9d7e3f2a1b4c5d6e 100644\n"
        "GIT binary patch\n"
        "literal 34\n"
        "pcmYc;N@pm7~<vWRb1ib8tUoj8tUldAL8ib8tNJ(004y$3|0UF\n"
        "\n"
        "literal 9\n"
        "QcmYc;N@pm7~<vW06c*NH2?qr\n"
        "\n"
    )


def test_a_source_file_saved_as_binary_fails_the_guard(tmp_path: Path):
    chk = CheckSpec(name="dg", type="diff_guard", layer="behavior", config={"anti_cheat": True})

    # One NUL byte in src/test_x.py, or `*.py -diff` in a .gitattributes the agent wrote,
    # makes git save the change with no added lines to scan.
    hidden = check_diff_guard(
        chk,
        _make_ctx(
            tmp_path / "hidden",
            changed_files={"added": ["logo.png"], "modified": ["src/test_x.py"], "deleted": []},
            patch=_binary_section("logo.png") + _binary_section("src/test_x.py"),
        ),
    )
    assert hidden.verdict == "fail"
    assert hidden.details["unscannable_files"] == ["src/test_x.py"]
    assert "src/test_x.py" in hidden.notes

    harmless = check_diff_guard(
        chk,
        _make_ctx(
            tmp_path / "harmless",
            changed_files={"added": ["logo.png"], "modified": [], "deleted": ["src/old.py"]},
            patch=_binary_section("logo.png") + _binary_section("src/old.py", deleted=True),
        ),
    )
    assert harmless.verdict == "pass"


def test_text_paths_names_more_files_that_must_not_be_binary(tmp_path: Path):
    ctx = _make_ctx(
        tmp_path,
        changed_files={"added": [], "modified": ["src/FooTest.java"], "deleted": []},
        patch=_binary_section("src/FooTest.java"),
    )
    config = {"anti_cheat": True}
    chk = CheckSpec(name="dg", type="diff_guard", layer="behavior", config=config)
    assert check_diff_guard(chk, ctx).verdict == "pass"

    config["text_paths"] = ["*.java"]
    assert check_diff_guard(chk, ctx).details["unscannable_files"] == ["src/FooTest.java"]
