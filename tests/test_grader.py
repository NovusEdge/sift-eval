import json
import stat
import sys
import urllib.request
from pathlib import Path

import pytest

from sift_eval.checkers import CheckContext, run_builtin_check
from sift_eval.grader import GradeSummary, grade_run, grade_suite
from sift_eval.models import (
    SCHEMA_VERSION,
    CheckSpec,
    ConfigSpec,
    GraderSpec,
    RunRecord,
    SuiteSpec,
    TaskSpec,
)
from sift_eval.store import atomic_write_json, read_grade, write_trace_jsonl
from sift_eval.workspace import capture_diff, provision_workspace


def _make_run(
    tmp_path: Path,
    *,
    suite: str = "s",
    task: str = "t1",
    config: str = "c",
    trial_id: str = "t1",
    status: str = "ok",
    output: str = "hello",
    workspace: dict | None = None,
    subdir: Path | None = None,
) -> tuple[Path, RunRecord]:
    rdir = subdir if subdir is not None else (tmp_path / "trial1")
    rdir.mkdir(parents=True, exist_ok=True)
    (rdir / "output.txt").write_text(output, encoding="utf-8")
    run = RunRecord(
        schema_version=SCHEMA_VERSION,
        suite=suite,
        task=task,
        config=config,
        config_slug=config,
        model="m",
        trial_id=trial_id,
        started_at="2026-12-21T00:00:00Z",
        finished_at="2026-12-21T00:00:01Z",
        duration_ms=100,
        status=status,
        exit_code=0 if status == "ok" else 1,
        timed_out=False,
        error=None,
        usage=None,
        workspace=workspace,
        task_snapshot={"name": task},
        config_snapshot={"name": config, "ignore_globs": []},
    )
    atomic_write_json(rdir / "run.json", run.to_dict())
    return rdir, run


def test_grader_short_circuits_required_and_supports_exec_json_and_exit_fallback(tmp_path: Path):
    exec_json = tmp_path / "chk_json.py"
    exec_json.write_text(
        f"#!{sys.executable}\n"
        "import json\n"
        "print(json.dumps({'verdict': 'fail', 'score': 0.0, 'notes': 'nope'}))\n"
    )
    exec_json.chmod(exec_json.stat().st_mode | stat.S_IEXEC)

    rdir, run = _make_run(tmp_path, output="hello")
    task = TaskSpec(name="t1", prompt="p")
    grader = GraderSpec(
        name="default",
        checks=(
            CheckSpec(
                name="first",
                type="exec",
                layer="behavior",
                required=True,
                config={"cmd": str(exec_json)},
            ),
            CheckSpec(name="second", type="output", layer="outcome", config={"contains": "hello"}),
        ),
    )

    grade, action = grade_run(rdir, run, task, grader)
    assert action == "graded"
    assert grade.verdict == "fail"
    assert grade.checks[0].verdict == "fail"
    assert grade.checks[1].verdict == "skipped"
    assert read_grade(rdir, "default") == grade

    # Second call without regrade reports current
    _, action2 = grade_run(rdir, run, task, grader)
    assert action2 == "current"

    # Modifying exec script marks grade stale
    exec_json.write_text(
        f"#!{sys.executable}\n"
        "import json\n"
        "print(json.dumps({'verdict': 'pass', 'score': 1.0, 'notes': 'now ok'}))\n"
    )
    _, action3 = grade_run(rdir, run, task, grader, regrade=False)
    assert action3 == "stale"

    grade4, action4 = grade_run(rdir, run, task, grader, regrade=True)
    assert action4 == "graded"
    assert grade4.verdict == "pass"


def test_agent_error_always_grades_fail_even_when_checker_errors(tmp_path: Path):
    rdir, run = _make_run(tmp_path, status="agent_error", output="timed out")
    task = TaskSpec(name="t1", prompt="p")
    # trajectory check with required_tools on missing trace.jsonl returns "error"
    grader = GraderSpec(
        name="default",
        checks=(
            CheckSpec(
                name="traj",
                type="trajectory",
                layer="behavior",
                config={"required_tools": ["read_file"]},
            ),
        ),
    )
    grade, action = grade_run(rdir, run, task, grader)
    assert action == "graded"
    # Precedence rule: agent_error ALWAYS grades fail (never drops out of pass-rate n)
    assert grade.verdict == "fail"
    assert grade.checks[0].verdict == "error"
    assert "traj" in grade.checker_errors


def test_exec_exit_code_fallback_env_contract_and_timeout(tmp_path: Path):
    exec_exit = tmp_path / "chk_exit.py"
    exec_exit.write_text(
        f"#!{sys.executable}\n"
        "import json, os, sys\n"
        "assert os.environ['SIFT_TRIAL'] == 'trial-42'\n"
        "assert os.environ['SIFT_PASSTHROUGH_ENV'] == 'MY_TOKEN,CFG_VAR'\n"
        "assert os.environ['CFG_VAR'] == 'cfg_val'\n"
        "assert json.loads(os.environ['SIFT_TASK_JSON'])['name'] == 't1'\n"
        "assert json.loads(os.environ['SIFT_CHECK_JSON'])['name'] == 'exit_ok'\n"
        "print('plain text ok')\n"
        "sys.exit(0)\n"
    )
    exec_exit.chmod(exec_exit.stat().st_mode | stat.S_IEXEC)

    exec_fail = tmp_path / "chk_fail.py"
    exec_fail.write_text(
        f"#!{sys.executable}\n"
        "import sys\n"
        "print('plain text fail', file=sys.stderr)\n"
        "sys.exit(2)\n"
    )
    exec_fail.chmod(exec_fail.stat().st_mode | stat.S_IEXEC)

    exec_sleep = tmp_path / "chk_sleep.py"
    exec_sleep.write_text(
        f"#!{sys.executable}\n"
        "import time\n"
        "time.sleep(5)\n"
    )
    exec_sleep.chmod(exec_sleep.stat().st_mode | stat.S_IEXEC)

    rdir, run = _make_run(tmp_path, trial_id="trial-42", output="hello")
    task = TaskSpec(name="t1", prompt="p")
    grader = GraderSpec(
        name="default",
        checks=(
            CheckSpec(name="exit_ok", type="exec", layer="outcome", config={"cmd": str(exec_exit)}),
            CheckSpec(name="exit_fail", type="exec", layer="outcome", config={"cmd": str(exec_fail)}),
            CheckSpec(
                name="slow",
                type="exec",
                layer="outcome",
                timeout_secs=0.2,
                config={"cmd": str(exec_sleep)},
            ),
        ),
    )

    grade, action = grade_run(
        rdir,
        run,
        task,
        grader,
        passthrough_env=("MY_TOKEN",),
        config_env={"CFG_VAR": "cfg_val"},
    )
    assert action == "graded"
    assert grade.checks[0].verdict == "pass"
    assert grade.checks[0].score == 1.0
    assert grade.checks[0].metrics["exit_code"] == 0
    assert grade.checks[0].notes == "plain text ok"

    assert grade.checks[1].verdict == "fail"
    assert grade.checks[1].score == 0.0
    assert grade.checks[1].metrics["exit_code"] == 2
    assert "plain text fail" in grade.checks[1].notes

    assert grade.checks[2].verdict == "error"
    assert "timed out" in grade.checks[2].notes
    assert grade.verdict == "error"
    assert grade.checker_errors == ["slow"]


def test_shared_workspace_materialization_reuses_single_temp_dir_and_cleans_up(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    fixture = tmp_path / "fixture"
    fixture.mkdir()
    (fixture / "app.py").write_text("VAL = 1\n", encoding="utf-8")

    overlay = tmp_path / "overlay"
    overlay.mkdir()
    (overlay / "hidden.txt").write_text("secret-check\n", encoding="utf-8")

    ws = provision_workspace(str(fixture), ignore_globs=())
    (ws.path / "app.py").write_text("VAL = 2\n", encoding="utf-8")
    diff = capture_diff(ws.path, max_diff_bytes=1024 * 1024)
    import shutil

    shutil.rmtree(ws.path, ignore_errors=True)

    rdir, run = _make_run(
        tmp_path,
        workspace={
            "source": str(fixture),
            "baseline_tree_sha": ws.baseline_tree_sha,
            "diff_truncated": False,
        },
    )
    (rdir / "diff.patch").write_bytes(diff.patch_bytes)

    import sift_eval.grader as grader_mod

    seen_ws: list[Path] = []
    real_materialize = grader_mod.materialize_for_grading

    def _spy_materialize(*args, **kwargs) -> Path:
        p = real_materialize(*args, **kwargs)
        seen_ws.append(p)
        return p

    monkeypatch.setattr(grader_mod, "materialize_for_grading", _spy_materialize)

    task = TaskSpec(name="t1", prompt="p", overlay=overlay)
    grader = GraderSpec(
        name="ws_grader",
        checks=(
            CheckSpec(
                name="cmd_check",
                type="command",
                layer="outcome",
                needs_workspace=True,
                config={
                    "cmd": (
                        f"{sys.executable} -c "
                        "\"from pathlib import Path; "
                        "assert Path('app.py').read_text().strip() == 'VAL = 2'; "
                        "assert Path('hidden.txt').read_text().strip() == 'secret-check'; "
                        "print('WS OK')\""
                    ),
                    "stdout_contains": "WS OK",
                },
            ),
            CheckSpec(
                name="exec_ws",
                type="exec",
                layer="outcome",
                needs_workspace=True,
                config={
                    "cmd": (
                        f"{sys.executable} -c "
                        "\"import json, os; "
                        "from pathlib import Path; "
                        "assert os.environ['SIFT_WORKSPACE'] == str(Path.cwd()); "
                        "print(json.dumps({'verdict': 'pass', 'score': 1.0}))\""
                    ),
                },
            ),
        ),
    )

    grade, action = grade_run(rdir, run, task, grader)
    assert action == "graded"
    assert grade.verdict == "pass"
    assert len(seen_ws) == 1
    assert not seen_ws[0].exists()


def test_diff_truncated_fails_workspace_checks_without_materializing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    import sift_eval.grader as grader_mod

    def _boom(*args, **kwargs):
        raise AssertionError("materialize_for_grading must not be called when diff_truncated=True")

    monkeypatch.setattr(grader_mod, "materialize_for_grading", _boom)

    rdir, run = _make_run(
        tmp_path,
        workspace={
            "source": str(tmp_path / "missing"),
            "baseline_tree_sha": "deadbeef",
            "diff_truncated": True,
        },
    )
    task = TaskSpec(name="t1", prompt="p")
    grader = GraderSpec(
        name="default",
        checks=(
            CheckSpec(
                name="tests",
                type="test_truth",
                layer="outcome",
                required=True,
                needs_workspace=True,
                config={"framework": "pytest", "cmd": "pytest"},
            ),
            CheckSpec(
                name="out",
                type="output",
                layer="outcome",
                config={"contains": "hello"},
            ),
        ),
    )

    grade, action = grade_run(rdir, run, task, grader)
    assert action == "graded"
    assert grade.verdict == "fail"
    assert grade.checks[0].verdict == "fail"
    assert grade.checks[0].details == {"diff_truncated": True}
    assert "truncated" in grade.checks[0].notes.lower()
    assert grade.checks[1].verdict == "skipped"


def test_grade_suite_skips_infra_error_tracks_counts_and_parallel_jobs(tmp_path: Path):
    runs_dir = tmp_path / "runs"
    _make_run(
        tmp_path,
        suite="demo",
        task="t1",
        config="cfg1",
        trial_id="tr1",
        status="ok",
        output="hello world",
        subdir=runs_dir / "demo" / "t1" / "cfg1" / "tr1",
    )
    _make_run(
        tmp_path,
        suite="demo",
        task="t2",
        config="cfg1",
        trial_id="tr2",
        status="ok",
        output="hello again",
        subdir=runs_dir / "demo" / "t2" / "cfg1" / "tr2",
    )
    infra_dir, _ = _make_run(
        tmp_path,
        suite="demo",
        task="t1",
        config="cfg1",
        trial_id="tr_infra",
        status="infra_error",
        output="",
        subdir=runs_dir / "demo" / "t1" / "cfg1" / "tr_infra",
    )

    grader_v1 = GraderSpec(
        name="default",
        checks=(CheckSpec(name="out", type="output", layer="outcome", config={"contains": "hello"}),),
    )
    suite = SuiteSpec(
        name="demo",
        description="",
        root_dir=tmp_path,
        default_config="cfg1",
        default_grader="default",
        runs_dir=runs_dir,
        tasks={
            "t1": TaskSpec(name="t1", prompt="p1"),
            "t2": TaskSpec(name="t2", prompt="p2"),
        },
        configs={"cfg1": ConfigSpec(name="cfg1")},
        graders={"default": grader_v1},
    )

    summary1 = grade_suite(suite)
    assert isinstance(summary1, GradeSummary)
    assert summary1.graded == 2
    assert summary1.skipped_current == 0
    assert summary1.stale_detected == 0
    assert summary1.skipped_infra == 1
    assert len(summary1.results) == 2
    assert read_grade(infra_dir, "default") is None

    summary2 = grade_suite(suite)
    assert summary2.graded == 0
    assert summary2.skipped_current == 2
    assert summary2.stale_detected == 0
    assert summary2.skipped_infra == 1

    grader_v2 = GraderSpec(
        name="default",
        checks=(CheckSpec(name="out", type="output", layer="outcome", config={"contains": "again"}),),
    )
    suite_v2 = SuiteSpec(
        name="demo",
        description="",
        root_dir=tmp_path,
        default_config="cfg1",
        default_grader="default",
        runs_dir=runs_dir,
        tasks=suite.tasks,
        configs=suite.configs,
        graders={"default": grader_v2},
    )

    summary3 = grade_suite(suite_v2, regrade=False)
    assert summary3.graded == 0
    assert summary3.stale_detected == 2
    assert summary3.skipped_infra == 1

    summary4 = grade_suite(suite_v2, regrade=True, jobs=2)
    assert summary4.graded == 2
    assert summary4.skipped_infra == 1

    summary_filtered = grade_suite(suite_v2, tasks=["t2"])
    assert summary_filtered.skipped_current == 1
    assert summary_filtered.skipped_infra == 0
    assert summary_filtered.results[0][1].verdict == "pass"

    with pytest.raises(KeyError, match="Unknown grader"):
        grade_suite(suite_v2, grader_name="missing")


def test_run_builtin_check_dispatches_trajectory_and_decision_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    rdir, run = _make_run(tmp_path, output="done")
    write_trace_jsonl(
        rdir / "trace.jsonl",
        [{"type": "tool_call", "id": "1", "name": "read_file", "args": {}, "turn": 1}],
    )
    ctx = CheckContext(
        run_dir=rdir,
        run=run,
        task=TaskSpec(name="t1", prompt="p"),
        grade_artifacts_dir=rdir / "artifacts",
    )

    traj_res = run_builtin_check(
        CheckSpec(
            name="traj",
            type="trajectory",
            layer="behavior",
            config={"required_tools": ["read_file"]},
        ),
        ctx,
    )
    assert traj_res.verdict == "pass"

    class _FakeResp:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self) -> bytes:
            return json.dumps({"answers": {"q1": {"noul": 0.95, "confidence": 0.95}}}).encode("utf-8")

    monkeypatch.setattr(urllib.request, "urlopen", lambda _req, timeout=None: _FakeResp())
    dm_res = run_builtin_check(
        CheckSpec(
            name="dm",
            type="decision_model",
            layer="outcome",
            config={
                "provider": "ollama",
                "questions": [{"key": "q1", "type": "boolean", "instructions": "is it good?"}],
            },
        ),
        ctx,
    )
    assert dm_res.verdict == "pass"
