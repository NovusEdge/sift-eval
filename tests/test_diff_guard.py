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


def test_diff_guard_is_uncertain_on_truncated_diff(tmp_path: Path):
    ctx = _make_ctx(
        tmp_path,
        changed_files={"added": [], "modified": ["src/a.py"], "deleted": []},
        diff_truncated=True,
    )
    chk = CheckSpec(name="dg", type="diff_guard", layer="behavior")
    res = check_diff_guard(chk, ctx)
    assert (res.verdict, res.score) == ("uncertain", None)
    assert "truncated" in res.notes.lower()


def test_diff_guard_catches_skipif_true_and_double_plus_added_lines(tmp_path: Path):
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
