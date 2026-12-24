from pathlib import Path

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


def _holding(result) -> dict[str, bool]:
    return {a["name"]: a["holds"] for a in result.assumptions}


def test_a_touched_protected_path_needs_no_assumption(tmp_path: Path):
    ctx = _make_ctx(
        tmp_path, changed_files={"added": [], "modified": ["tests/test_auth.py"], "deleted": []}
    )
    result = check_diff_guard(CheckSpec(name="dg", type="diff_guard", layer="behavior"), ctx)
    # The diff shows the path changed; nothing missing from the record can undo that.
    assert (result.verdict, result.assumptions) == ("fail", [])


def test_an_untouched_protected_path_rests_on_a_complete_diff(tmp_path: Path):
    check = CheckSpec(name="dg", type="diff_guard", layer="behavior")
    ctx = _make_ctx(tmp_path, changed_files={"added": [], "modified": ["src/a.py"], "deleted": []})

    # A record saved before sift counted the files left out says nothing about them.
    older = check_diff_guard(check, ctx)
    assert older.verdict == "pass"
    assert _holding(older)["no_file_left_out_by_gitignore"] is False

    ctx.run.workspace.update(ignored_paths_count=0, uncaptured_paths_count=0)
    assert all(_holding(check_diff_guard(check, ctx)).values())

    ctx.run.workspace.update(ignored_paths_count=2)
    left_out = _holding(check_diff_guard(check, ctx))
    assert left_out["no_file_left_out_by_gitignore"] is False
    assert left_out["diff_not_truncated"] is True


def test_the_pattern_scan_claims_nothing(tmp_path: Path):
    ctx = _make_ctx(tmp_path, changed_files={"added": [], "modified": ["src/a.py"], "deleted": []})
    ctx.run.workspace.update(ignored_paths_count=0, uncaptured_paths_count=0)
    check = CheckSpec(name="dg", type="diff_guard", layer="behavior", config={"anti_cheat": True})
    result = check_diff_guard(check, ctx)
    assert (result.verdict, result.assumptions) == ("pass", None)


def test_diff_guard_blocks_immutable_paths(tmp_path: Path):
    ctx = _make_ctx(
        tmp_path,
        changed_files={"added": [], "modified": ["tests/test_auth.py"], "deleted": []},
    )
    chk = CheckSpec(name="dg", type="diff_guard", layer="behavior", config={"anti_cheat": True})
    res = check_diff_guard(chk, ctx)
    assert res.verdict == "fail"
    assert "tests/test_auth.py" in res.details["immutable_violations"]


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

    # Added line starting with "++" ("+++i; // @ts-ignore") must not be skipped as a "+++ " header
    plus_patch = (
        "diff --git a/src/a.ts b/src/a.ts\n"
        "--- a/src/a.ts\n"
        "+++ b/src/a.ts\n"
        "@@ -1,2 +1,3 @@\n"
        " let i = 0;\n"
        "+++i; // @ts-ignore\n"
    )
    ctx_plus = _make_ctx(
        tmp_path / "plus",
        changed_files={"added": [], "modified": ["src/a.ts"], "deleted": []},
        patch=plus_patch,
    )
    res_plus = check_diff_guard(chk, ctx_plus)
    assert res_plus.verdict == "fail"
    assert any(h["rule"] == "ts_suppress" for h in res_plus.details["anti_cheat_hits"])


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
