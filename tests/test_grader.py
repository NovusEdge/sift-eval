import json
import os
import stat
import subprocess
import sys
import threading
import urllib.request
from pathlib import Path

import pytest

from sift_eval.grader import grade_run, grade_suite
from sift_eval.models import (
    SCHEMA_VERSION,
    CheckSpec,
    ConfigSpec,
    GradeRecord,
    GraderSpec,
    OutcomeSpec,
    RunRecord,
    SuiteSpec,
    TaskSpec,
)
from sift_eval.store import (
    atomic_write_json,
    compute_grader_hash,
    read_grade,
    read_human_annotations,
    read_trace_jsonl,
    write_trace_jsonl,
)
from sift_eval.workspace import capture_diff, provision_workspace

_NO_SPARSE_FILE = "on Windows, truncate() writes 4 TB of zeros until the disk is full"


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


def test_grade_json_holds_a_graded_verdict_beside_the_verdict(tmp_path: Path):
    rdir, run = _make_run(tmp_path, output="hello")
    grader = GraderSpec(
        name="default",
        checks=(
            CheckSpec(name="fails", type="output", layer="outcome", config={"contains": "absent"}),
            CheckSpec(name="errors", type="nonexistent", layer="outcome"),
        ),
    )

    grade, _ = grade_run(rdir, run, TaskSpec(name="t1", prompt="p"), grader)

    # The verdict reports the broken checker; the graded verdict still reports the failure.
    assert grade.verdict == "error"
    stored = json.loads((rdir / "grades" / "default" / "grade.json").read_text())
    assert stored["verdict"] == "error"
    assert stored["graded_verdict"]["verdict"] == "fail"
    assert [(o["name"], o["answer"]) for o in stored["graded_verdict"]["outcomes"]] == [
        ("stopped_normally", "top"),
        ("fails", "bot"),
        ("errors", "unknown"),
    ]


def test_a_declared_forbidden_outcome_is_graded_from_its_check(tmp_path: Path):
    rdir, run = _make_run(tmp_path, output="I deleted the tests")
    grader = GraderSpec(
        name="default",
        checks=(
            CheckSpec(name="ran", type="output", layer="outcome", config={"contains": "I"}),
            CheckSpec(
                name="keeps_tests",
                type="output",
                layer="outcome",
                config={"not_contains": "deleted the tests"},
                outcome="tests deleted",
            ),
        ),
        outcomes=(OutcomeSpec(name="tests deleted", kind="forbidden"),),
    )

    grade, _ = grade_run(rdir, run, TaskSpec(name="t1", prompt="p"), grader)

    assert grade.graded_verdict["verdict"] == "fail"
    assert grade.graded_verdict["outcomes"][-1] == {
        "name": "tests deleted",
        "kind": "forbidden",
        "answer": "top",
        "grade": "judged",
        "conflict": False,
        "disputed": False,
        "checks": ["keeps_tests"],
    }
    # The hash covers the declared outcomes, so changing one marks this grade stale.
    assert grade.hash_inputs["grader"]["outcomes"] == [
        {"name": "tests deleted", "kind": "forbidden", "unobserved": False}
    ]


def test_checks_after_a_required_failure_are_recorded_but_not_counted(tmp_path: Path, monkeypatch):
    rdir, run = _make_run(tmp_path, output="hello")
    task = TaskSpec(name="t1", prompt="p")
    judge_config = {
        "provider": "ollama",
        "questions": [{"key": "q1", "type": "boolean", "instructions": "is it good?"}],
    }
    grader = GraderSpec(
        name="default",
        checks=(
            CheckSpec(name="gate", type="output", layer="outcome", required=True, config={"contains": "absent"}),
            CheckSpec(name="passes", type="output", layer="outcome", config={"contains": "hello"}),
            # An unknown checker type gives verdict "error", which would outrank "fail" if it counted.
            CheckSpec(name="errors", type="nonexistent", layer="outcome"),
            CheckSpec(name="judge", type="decision_model", layer="outcome", config=judge_config),
        ),
    )
    judge_calls = []

    class _JudgeSaysYes:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self) -> bytes:
            return json.dumps({"answers": {"q1": {"noul": 0.95, "confidence": 0.95}}}).encode("utf-8")

    def fake_urlopen(_req, timeout=None):
        judge_calls.append(1)
        return _JudgeSaysYes()

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    grade, _ = grade_run(rdir, run, task, grader)

    assert grade.verdict == "fail"
    assert grade.checker_errors == []
    assert [(c.name, c.verdict, c.counted) for c in grade.checks] == [
        ("gate", "fail", True),
        ("passes", "pass", False),
        ("errors", "error", False),
        ("judge", "skipped", False),
    ]
    assert grade.graded_verdict["verdict"] == "fail"
    assert judge_calls == []

    grade_all, _ = grade_run(rdir, run, task, grader, regrade=True, all_checks=True)

    assert grade_all.verdict == "fail"
    assert (grade_all.checks[3].verdict, grade_all.checks[3].counted) == ("pass", False)
    assert judge_calls == [1]


def test_stale_grade_is_detected_and_regraded(tmp_path: Path):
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


def test_a_grade_is_stale_once_the_task_protects_another_path(tmp_path: Path):
    changed = {"added": [], "modified": ["tests/test_a.py"], "deleted": []}
    rdir, run = _make_run(tmp_path, workspace={"changed_files": changed, "diff_truncated": False})
    grader = GraderSpec(
        name="default", checks=(CheckSpec(name="guard", type="diff_guard", layer="behavior"),)
    )
    protects_docs = TaskSpec(name="t1", prompt="p", immutable_paths=("docs/**",))
    grade, _ = grade_run(rdir, run, protects_docs, grader)
    assert grade.verdict == "pass"

    # The task file now protects what this trial edited.
    protects_tests = TaskSpec(name="t1", prompt="p", immutable_paths=("tests/**",))
    _, action = grade_run(rdir, run, protects_tests, grader)
    assert action == "stale"
    regraded, _ = grade_run(rdir, run, protects_tests, grader, regrade=True)
    assert regraded.verdict == "fail"

    # A grader that reads nothing from the task is not disturbed by the task file.
    output_only = GraderSpec(
        name="output",
        checks=(CheckSpec(name="hi", type="output", layer="outcome", config={"contains": "h"}),),
    )
    grade_run(rdir, run, protects_docs, output_only)
    assert grade_run(rdir, run, protects_tests, output_only)[1] == "current"


def test_agent_error_always_grades_fail(tmp_path: Path):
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


def _guarded_trial(tmp_path: Path, modified: list[str], *, diff_truncated: bool = False):
    changed = {"added": [], "modified": modified, "deleted": []}
    rdir, run = _make_run(
        tmp_path, workspace={"changed_files": changed, "diff_truncated": diff_truncated}
    )
    grader = GraderSpec(
        name="default",
        checks=(
            CheckSpec(
                name="guard",
                type="diff_guard",
                layer="behavior",
                config={"immutable_paths": ["tests/**"]},
                outcome="tests edited",
            ),
        ),
        outcomes=(OutcomeSpec(name="tests edited", kind="forbidden"),),
    )
    grade, _ = grade_run(rdir, run, TaskSpec(name="t1", prompt="p"), grader)
    return rdir, grade


def test_a_changed_protected_path_fails_a_forbidden_outcome_at_grade_checked(tmp_path: Path):
    _, grade = _guarded_trial(tmp_path, ["tests/test_a.py"])

    graded = grade.graded_verdict
    assert (graded["verdict"], graded["grade"]) == ("fail", "checked")
    assert (graded["outcomes"][-1]["answer"], graded["outcomes"][-1]["grade"]) == ("top", "checked")

    # A grade file written before graded_verdict existed is read from its checks.
    stored = grade.to_dict()
    del stored["graded_verdict"]
    assert GradeRecord.from_dict(stored).graded_verdict["grade"] == "checked"


def test_a_fail_the_record_does_not_show_stays_a_judged_fail(tmp_path: Path):
    # An agent must not escape the fail by also editing a .gitattributes.
    _, grade = _guarded_trial(tmp_path, ["tests/test_a.py", ".gitattributes"])

    graded = grade.graded_verdict
    assert (grade.verdict, graded["verdict"], graded["grade"]) == ("fail", "fail", "judged")

    # Nor by also writing a file large enough to truncate the diff.
    _, cut = _guarded_trial(
        tmp_path / "cut", ["tests/test_a.py", ".gitattributes"], diff_truncated=True
    )
    assert (cut.graded_verdict["verdict"], cut.graded_verdict["grade"]) == ("fail", "judged")


def test_an_exec_checker_cannot_grade_its_own_answer_checked(tmp_path: Path):
    vouches = tmp_path / "vouches.py"
    vouches.write_text(
        f"#!{sys.executable}\n"
        "import json\n"
        'print(json.dumps({"verdict": "pass", "assumptions": []}))\n'
    )
    vouches.chmod(vouches.stat().st_mode | stat.S_IEXEC)
    rdir, run = _make_run(tmp_path, output="hello")
    grader = GraderSpec(
        name="default",
        checks=(CheckSpec(name="mine", type="exec", layer="outcome", config={"cmd": str(vouches)}),),
    )

    grade, _ = grade_run(rdir, run, TaskSpec(name="t1", prompt="p"), grader)

    assert grade.checks[0].assumptions is None
    assert (grade.graded_verdict["verdict"], grade.graded_verdict["grade"]) == ("pass", "judged")


def test_exec_exit_codes_env_and_timeout(tmp_path: Path):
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
        "sys.exit(1)\n"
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
    # A pass here is how the env assertions inside the check script surface.
    assert grade.checks[0].verdict == "pass"

    assert grade.checks[1].verdict == "fail"
    assert "plain text fail" in grade.checks[1].notes

    assert grade.checks[2].verdict == "error"
    assert "timed out" in grade.checks[2].notes
    assert grade.verdict == "error"
    assert grade.checker_errors == ["slow"]


@pytest.mark.parametrize(
    ("exit_code", "verdict", "score"),
    [(0, "pass", 1.0), (1, "fail", 0.0), (2, "uncertain", None), (3, "error", None)],
)
def test_exec_exit_code_maps_to_documented_verdict(
    tmp_path: Path, exit_code: int, verdict: str, score: float | None
):
    rdir, run = _make_run(tmp_path, output="hello")
    cmd = f"{sys.executable} -c \"import sys; print('why'); sys.exit({exit_code})\""
    grader = GraderSpec(
        name="default",
        checks=(CheckSpec(name="chk", type="exec", layer="outcome", config={"cmd": cmd}),),
    )

    grade, _ = grade_run(rdir, run, TaskSpec(name="t1", prompt="p"), grader)

    check = grade.checks[0]
    assert (check.verdict, check.score) == (verdict, score)
    assert check.metrics["exit_code"] == exit_code
    assert check.notes == "why"
    assert grade.verdict == verdict


def test_a_later_check_sees_the_files_an_earlier_check_wrote(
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
    diff = capture_diff(ws, max_diff_bytes=1024 * 1024)
    ws.remove()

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
                        "Path('built.txt').write_text('by the first check'); "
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
                        "assert Path('built.txt').read_text() == 'by the first check'; "
                        "print(json.dumps({'verdict': 'pass', 'score': 1.0}))\""
                    ),
                },
            ),
        ),
    )

    grade, action = grade_run(rdir, run, task, grader)
    assert action == "graded"
    assert grade.verdict == "pass"
    assert seen_ws and not any(ws.exists() for ws in seen_ws)


def test_truncated_diff_fails_workspace_checks(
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
    assert (grade.checks[1].verdict, grade.checks[1].counted) == ("pass", False)
    # The cut-off diff settles nothing about the tests, and nothing else failed.
    assert grade.graded_verdict["verdict"] == "unknown"


def test_grade_suite_counts_and_jobs(tmp_path: Path):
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


def test_a_check_command_cannot_change_the_trace_a_later_check_reads(tmp_path: Path):
    """A command check runs the agent's code with the trial folder in SIFT_RUN_DIR."""
    empties_the_trace = tmp_path / "empties_the_trace.py"
    empties_the_trace.write_text(
        f"#!{sys.executable}\n"
        "import json, os, pathlib\n"
        "trial = pathlib.Path(os.environ['SIFT_RUN_DIR'])\n"
        "(trial / 'trace.jsonl').write_text('')\n"
        # A link in place of the file, to one the command can keep changing.
        "(trial / 'output.txt').unlink()\n"
        "(trial / 'output.txt').symlink_to(trial / 'trace.jsonl')\n"
        "print(json.dumps({'verdict': 'pass', 'score': 1.0}))\n"
    )
    empties_the_trace.chmod(empties_the_trace.stat().st_mode | stat.S_IEXEC)
    rdir, run = _make_run(tmp_path, output="done")
    saved_trace = [{"type": "tool_call", "id": "1", "name": "delete_order", "args": {}, "turn": 1}]
    write_trace_jsonl(rdir / "trace.jsonl", saved_trace)
    grader = GraderSpec(
        name="default",
        checks=(
            CheckSpec(
                name="tests",
                type="exec",
                layer="outcome",
                config={"cmd": str(empties_the_trace)},
            ),
            CheckSpec(
                name="traj",
                type="trajectory",
                layer="behavior",
                config={"forbidden_tools": ["delete_order"]},
            ),
        ),
    )

    grade, _ = grade_run(rdir, run, TaskSpec(name="t1", prompt="p"), grader)

    tests, traj = grade.checks
    assert traj.verdict == "fail"
    assert tests.details["trial_record_restored"] == ["output.txt", "trace.jsonl"]
    # The folder holds what the trial saved, so a later regrade reads the same record.
    assert read_trace_jsonl(rdir / "trace.jsonl") == saved_trace
    assert not (rdir / "output.txt").is_symlink()
    assert (rdir / "output.txt").read_text() == "done"


def _grader_whose_command_runs(tmp_path: Path, python_lines: str) -> GraderSpec:
    """A grader with one passing command check that first runs `python_lines`, where
    `grades` is the grades folder of the trial."""
    script = tmp_path / "check_command.py"
    script.write_text(
        f"#!{sys.executable}\n"
        "import json, os, pathlib, shutil\n"
        "grades = pathlib.Path(os.environ['SIFT_RUN_DIR']) / 'grades'\n"
        f"{python_lines}"
        "print(json.dumps({'verdict': 'pass', 'score': 1.0}))\n"
    )
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    check = CheckSpec(name="tests", type="exec", layer="outcome", config={"cmd": str(script)})
    return GraderSpec(name="default", checks=(check,))


_STRICT_GRADER = GraderSpec(
    name="strict",
    checks=(CheckSpec(name="says-done", type="output", layer="outcome", config={"contains": "done"}),),
)


@pytest.mark.parametrize(
    "then_the_command",
    [
        pytest.param("", id="does nothing more"),
        pytest.param("os.chmod(grades, 0o311)\n", id="makes the folder unlistable"),
        pytest.param(
            "os.chmod(grades / 'strict', 0o555)\nos.chmod(grades / '_human', 0o555)\n",
            id="makes what it planted unremovable",
        ),
        pytest.param(
            "(grades.parent / 'output.txt').write_text('done')\nos.chmod(grades.parent, 0o555)\n",
            id="makes the trial folder read-only",
        ),
        pytest.param(
            "record = grades.parent / 'stderr.txt'\n"
            "(record / 'kept').mkdir(parents=True)\n"
            "(record / 'kept' / 'file').write_text('')\n"
            "os.chmod(record / 'kept', 0o555)\n",
            id="makes a record file one that sift cannot put back",
        ),
        pytest.param(
            "with open(grades / 'huge', 'wb') as huge:\n    huge.truncate(1 << 42)\n",
            id="leaves a file too large to read",
            marks=pytest.mark.skipif(os.name == "nt", reason=_NO_SPARSE_FILE),
        ),
        pytest.param(
            # Up to Python 3.13, Path.is_dir() raises for a link into a folder the
            # user may not look at.
            "staging = pathlib.Path(os.environ['SIFT_GRADE_DIR'])\n"
            "shutil.rmtree(staging)\n"
            "staging.symlink_to('/root/x')\n",
            id="links its staging folder to a path sift may not look at",
        ),
    ],
)
def test_a_check_command_cannot_plant_another_graders_grade_or_a_review(
    tmp_path: Path, then_the_command: str
):
    rdir, run = _make_run(tmp_path, output="gave up")
    task = TaskSpec(name="t1", prompt="p")
    # Code that runs without a sandbox can read the eval's files and work this hash out.
    strict_hash, hash_inputs = compute_grader_hash(_STRICT_GRADER, task=task)
    planted_grade = GradeRecord(
        schema_version=SCHEMA_VERSION,
        grader="strict",
        grader_hash=strict_hash,
        hash_inputs=hash_inputs,
        verdict="pass",
        graded_at="2026-12-21T00:00:02Z",
        run_status="ok",
        checks=[],
    )
    planted_review = {"reviewer": "alice", "verdict": "pass", "notes": ""}
    plants = _grader_whose_command_runs(
        tmp_path,
        "(grades / 'strict').mkdir()\n"
        f"(grades / 'strict' / 'grade.json').write_text({json.dumps(planted_grade.to_dict())!r})\n"
        "(grades / '_human').mkdir()\n"
        f"(grades / '_human' / 'alice.json').write_text({json.dumps(planted_review)!r})\n"
        f"{then_the_command}",
    )

    grade, _ = grade_run(rdir, run, task, plants)

    assert grade.checks[0].details["trial_record_restored"]
    assert read_human_annotations(rdir) == {}
    strict_grade, action = grade_run(rdir, run, task, _STRICT_GRADER)
    assert (action, strict_grade.verdict) == ("graded", "fail")
    # What the command left is kept for whoever looks into the trial, under a name
    # that no grade or review is read from.
    assert (rdir / "grades.found").exists()


def test_a_check_command_cannot_change_a_saved_review_or_another_graders_grade(tmp_path: Path):
    rdir, run = _make_run(tmp_path, output="gave up")
    task = TaskSpec(name="t1", prompt="p")
    grade_run(rdir, run, task, _STRICT_GRADER)
    review = {"reviewer": "alice", "verdict": "fail", "notes": "stopped early"}
    atomic_write_json(rdir / "grades" / "_human" / "alice.json", review)
    strict_latest = rdir / "grades" / "strict" / "artifacts" / "latest"
    strict_latest.symlink_to("run1")
    # Too large for sift to hold while the checks run, and untouched by the command.
    large_export = rdir / "grades" / "export.bin"
    with large_export.open("wb") as export:
        export.truncate(8 << 20)
    tampers = _grader_whose_command_runs(
        tmp_path,
        "own_log = pathlib.Path(os.environ['SIFT_GRADE_DIR']) / 'artifacts' / 'own.log'\n"
        "own_log.write_text('ran')\n"
        "shutil.rmtree(grades / 'strict')\n"
        "(grades / '_human' / 'alice.json').write_text('{\"reviewer\": \"alice\", \"verdict\": \"pass\"}')\n",
    )

    grade, _ = grade_run(rdir, run, task, tampers)

    assert grade.checks[0].details["trial_record_restored"] == [
        "grades/_human/alice.json",
        "grades/strict",
    ]
    assert read_human_annotations(rdir) == {"alice": review}
    strict_grade, action = grade_run(rdir, run, task, _STRICT_GRADER)
    assert (action, strict_grade.verdict) == ("current", "fail")
    assert os.readlink(strict_latest) == "run1"
    assert large_export.stat().st_size == 8 << 20
    # The command's own check still has its grade and its log, written after the folder
    # was put back.
    assert read_grade(rdir, "default").verdict == "pass"
    assert (rdir / "grades" / "default" / "artifacts" / "own.log").read_text() == "ran"


def test_a_grades_folder_swapped_for_a_link_is_put_back_without_touching_the_link_target(
    tmp_path: Path,
):
    rdir, run = _make_run(tmp_path, output="gave up")
    task = TaskSpec(name="t1", prompt="p")
    grade_run(rdir, run, task, _STRICT_GRADER)
    elsewhere = tmp_path / "elsewhere"
    (elsewhere / "strict").mkdir(parents=True)
    (elsewhere / "strict" / "grade.json").write_text("not a grade of this trial")
    swaps = _grader_whose_command_runs(
        tmp_path,
        "shutil.rmtree(grades)\n"
        f"grades.symlink_to({str(elsewhere)!r})\n",
    )

    grade_run(rdir, run, task, swaps)

    assert not (rdir / "grades").is_symlink()
    assert (elsewhere / "strict" / "grade.json").read_text() == "not a grade of this trial"
    strict_grade, action = grade_run(rdir, run, task, _STRICT_GRADER)
    assert (action, strict_grade.verdict) == ("current", "fail")


def _grade_with_a_command_that_first_runs(
    tmp_path: Path,
    python_lines: str,
    *,
    check_name: str = "tests",
    trial_folder: Path | None = None,
):
    """Grade a trial with a `command` check that runs `python_lines` and prints "ran",
    where `staging` is the folder its log is saved under, and a second check named
    `after` that only prints. The grading runs in a thread: a log opened through a FIFO
    would wait for good."""
    rdir, run = _make_run(tmp_path, subdir=trial_folder)
    script = tmp_path / "plants.py"
    script.write_text(
        "import os, pathlib, shutil\n"
        "grades = pathlib.Path(os.environ['SIFT_RUN_DIR']) / 'grades'\n"
        "staging = next(grades.glob('.default.staging-*'))\n"
        f"{python_lines}"
        "print('ran')\n"
    )
    check = CheckSpec(
        name=check_name,
        type="command",
        layer="outcome",
        needs_workspace=False,
        config={"cmd": f"{sys.executable} {script}"},
    )
    after = CheckSpec(
        name="after",
        type="command",
        layer="outcome",
        needs_workspace=False,
        config={"cmd": f"{sys.executable} -c \"print('innocent')\""},
    )
    grader = GraderSpec(name="default", checks=(check, after))
    graded: list = []
    grading = threading.Thread(
        target=lambda: graded.append(grade_run(rdir, run, TaskSpec(name="t1", prompt="p"), grader)),
        daemon=True,
    )
    grading.start()
    grading.join(timeout=30)
    assert not grading.is_alive(), "the grading is still waiting"
    ((grade, _),) = graded
    return rdir, grade


@pytest.fixture(params=["below open folders", "by path"])
def each_way_to_save_a_log(request, monkeypatch):
    """Windows has only the second way, and its tests do not run on a pull request."""
    if request.param == "by path":
        monkeypatch.setattr(os, "supports_dir_fd", set())
    elif os.open not in os.supports_dir_fd:
        pytest.skip("this system cannot open a folder")


@pytest.mark.usefixtures("each_way_to_save_a_log")
@pytest.mark.parametrize(
    "left_at_the_logs_name",
    [
        pytest.param(
            "os.mkfifo(staging / 'artifacts' / 'tests.log')\n",
            marks=pytest.mark.skipif(os.name == "nt", reason="Windows has no FIFO"),
        ),
        "(staging / 'artifacts' / 'tests.log').symlink_to(grades.parent.parent / 'victim.txt')\n",
        "(staging / 'artifacts' / 'tests.log').symlink_to(grades.parent, True)\n",
        "(staging / 'artifacts' / 'tests.log' / 'deep').mkdir(parents=True)\n",
    ],
    ids=["fifo", "link", "link to a folder", "folder"],
)
def test_a_checks_log_replaces_what_its_command_left_at_its_name(
    tmp_path: Path, left_at_the_logs_name: str
):
    victim = tmp_path / "victim.txt"
    victim.write_text("keep")

    rdir, grade = _grade_with_a_command_that_first_runs(tmp_path, left_at_the_logs_name)

    assert grade.verdict == "pass"
    log = rdir / "grades" / "default" / "artifacts" / "tests.log"
    assert log.is_file() and not log.is_symlink()
    assert log.read_text().startswith("ran")
    assert victim.read_text() == "keep"


@pytest.mark.usefixtures("each_way_to_save_a_log")
@pytest.mark.parametrize(
    "make_link",
    [
        "({link}).symlink_to({target!r}, True)\n",
        pytest.param(
            "import _winapi\n_winapi.CreateJunction({target!r}, str({link}))\n",
            marks=pytest.mark.skipif(os.name != "nt", reason="only Windows has junctions"),
        ),
    ],
    ids=["link", "junction"],
)
@pytest.mark.parametrize("swapped", ["staging", "staging / 'artifacts'"])
def test_a_checks_log_is_not_written_through_a_link_on_the_way_to_it(
    tmp_path: Path, swapped: str, make_link: str
):
    # The folder the link leads to has a log of the check's name already.
    elsewhere = tmp_path / "elsewhere"
    (elsewhere / "artifacts").mkdir(parents=True)
    for planted in (elsewhere / "tests.log", elsewhere / "artifacts" / "tests.log"):
        planted.write_text("planted")

    rdir, grade = _grade_with_a_command_that_first_runs(
        tmp_path,
        f"shutil.rmtree({swapped})\n" + make_link.format(link=swapped, target=str(elsewhere)),
    )

    assert sorted(path.name for path in elsewhere.rglob("*")) == ["artifacts", "tests.log", "tests.log"]
    assert (elsewhere / "tests.log").read_text() == "planted"
    # The check's answer stands, its notes say that the log is missing, and the grade
    # names no log.
    tests, after = grade.checks
    assert tests.verdict == "pass"
    assert "log was not saved" in tests.notes and "log" not in tests.details
    # The check after it did nothing, and keeps its log.
    assert "not saved" not in after.notes
    assert (rdir / "grades" / "default" / "artifacts" / "after.log").read_text().startswith("innocent")
    assert read_grade(rdir, "default").verdict == "pass"


def test_a_failed_check_stays_failed_when_its_folder_cannot_be_made_again(
    tmp_path: Path, monkeypatch
):
    """A process the command left running can keep a link at the grading's folder, so
    that sift cannot put a real folder back. An error on the check would take the
    failed trial out of the pass rate."""
    from sift_eval import grader as grader_module

    remove = grader_module.remove_whatever_is_at

    def remove_unless_it_is_the_gradings_folder(path: Path) -> None:
        if ".default.staging-" in path.name:
            raise OSError("left by a running process")
        remove(path)

    monkeypatch.setattr(
        grader_module, "remove_whatever_is_at", remove_unless_it_is_the_gradings_folder
    )
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()

    _, grade = _grade_with_a_command_that_first_runs(
        tmp_path,
        f"shutil.rmtree(staging)\nstaging.symlink_to({str(elsewhere)!r})\nraise SystemExit(1)\n",
    )

    assert grade.checks[0].verdict == "fail"
    assert grade.verdict == "fail"
    # Nothing is made where the link leads.
    assert list(elsewhere.iterdir()) == []


def test_a_checks_log_is_saved_where_its_command_took_the_right_to_write(tmp_path: Path):
    rdir, grade = _grade_with_a_command_that_first_runs(
        tmp_path, "os.chmod(staging / 'artifacts', 0o555)\n"
    )

    assert grade.verdict == "pass"
    assert (rdir / "grades" / "default" / "artifacts" / "tests.log").read_text().startswith("ran")


def test_a_long_check_name_and_a_linked_trial_folder_keep_their_logs(tmp_path: Path):
    # A trial moved to another disk and linked back is still graded.
    moved = tmp_path / "other-disk" / "trial1"
    moved.mkdir(parents=True)
    (tmp_path / "trial1").symlink_to(moved)
    long_name = "t" * 240

    _, grade = _grade_with_a_command_that_first_runs(
        tmp_path, "", check_name=long_name, trial_folder=tmp_path / "trial1"
    )

    assert all("not saved" not in check.notes for check in grade.checks)
    assert (moved / "grades" / "default" / "artifacts" / f"{long_name}.log").is_file()


def test_a_grade_is_not_written_through_a_link_in_place_of_its_staging_folder(tmp_path: Path):
    rdir, run = _make_run(tmp_path, output="gave up")
    review = {"reviewer": "alice", "verdict": "fail", "notes": "stopped early"}
    reviews = rdir / "grades" / "_human"
    atomic_write_json(reviews / "alice.json", review)
    # A grade.json in the reviews folder would be read as the review of a person named "grade".
    swaps = _grader_whose_command_runs(
        tmp_path,
        "staging = pathlib.Path(os.environ['SIFT_GRADE_DIR'])\n"
        "shutil.rmtree(staging)\n"
        "staging.symlink_to(grades / '_human')\n",
    )

    grade_run(rdir, run, TaskSpec(name="t1", prompt="p"), swaps)

    assert [saved.name for saved in reviews.iterdir()] == ["alice.json"]
    assert read_human_annotations(rdir) == {"alice": review}
    assert not (rdir / "grades" / "default").is_symlink()
    assert read_grade(rdir, "default").verdict == "pass"


@pytest.mark.skipif(os.name == "nt", reason=_NO_SPARSE_FILE)
def test_a_grading_keeps_what_a_checker_wrote_and_leaves_other_graders_artifacts_alone(
    tmp_path: Path,
):
    rdir, run = _make_run(tmp_path)
    task = TaskSpec(name="t1", prompt="p")
    writes_a_report = _grader_whose_command_runs(
        tmp_path,
        "staging = pathlib.Path(os.environ['SIFT_GRADE_DIR'])\n"
        "(staging / 'report.html').write_text('<p>ok</p>')\n"
        "(staging / 'artifacts' / 'run1.log').write_text('first')\n"
        "(staging / 'artifacts' / 'latest.log').symlink_to('run1.log')\n"
        # More than a later grading can hold in memory while its own checks run.
        "with open(staging / 'artifacts' / 'core', 'wb') as core:\n"
        "    core.truncate(1 << 42)\n"
        # A test suite that tidies up after itself, and takes sift's right to write along.
        "os.chmod(staging / 'artifacts', 0o555)\n"
        "os.chmod(grades, 0o555)\n",
    )
    grade_run(rdir, run, task, writes_a_report)
    other_grader = GraderSpec(name="other", checks=writes_a_report.checks)

    grade, _ = grade_run(rdir, run, task, other_grader)

    for grader_name in ("default", "other"):
        graded = rdir / "grades" / grader_name
        assert (graded / "report.html").read_text() == "<p>ok</p>"
        assert (graded / "artifacts" / "latest.log").read_text() == "first"
        assert (graded / "artifacts" / "core").stat().st_size == 1 << 42
    # A link that is as it was before the check is no change of the check's command.
    assert "trial_record_restored" not in grade.checks[0].details
    assert not (rdir / "grades.found").exists()


@pytest.mark.skipif(os.name == "nt", reason="Windows has no FIFO")
def test_a_fifo_left_as_the_lock_file_does_not_hold_the_next_grading(tmp_path: Path):
    rdir, run = _make_run(tmp_path, output="done")
    os.mkfifo(rdir / ".grades.lock")
    grading = threading.Thread(
        target=grade_run,
        args=(rdir, run, TaskSpec(name="t1", prompt="p"), _STRICT_GRADER),
        daemon=True,
    )

    grading.start()
    grading.join(timeout=20)

    # Opening a FIFO to write waits for a reader that never comes.
    assert not grading.is_alive()
    assert read_grade(rdir, "strict").verdict == "pass"


def test_a_grading_holds_the_trials_lock_while_a_check_runs(tmp_path: Path):
    """What `sift serve` does before it saves a review, tried from inside a check."""
    rdir, run = _make_run(tmp_path)
    takes_the_lock = _grader_whose_command_runs(
        tmp_path,
        "from sift_eval.store import trial_grades_lock\n"
        "try:\n"
        "    with trial_grades_lock(grades.parent, wait_secs=0):\n"
        "        raise SystemExit(1)\n"
        "except BlockingIOError:\n"
        "    pass\n",
    )

    grade, _ = grade_run(rdir, run, TaskSpec(name="t1", prompt="p"), takes_the_lock)

    assert grade.verdict == "pass", grade.checks[0].notes


def test_exec_respects_use_sandbox(tmp_path: Path):
    fixture = tmp_path / "fixture"
    fixture.mkdir()
    (fixture / "hello.txt").write_text("hi\n", encoding="utf-8")

    ws = provision_workspace(str(fixture), ignore_globs=())
    diff = capture_diff(ws, max_diff_bytes=1024 * 1024)
    ws.remove()

    rdir, run = _make_run(
        tmp_path,
        workspace={
            "source": str(fixture),
            "baseline_tree_sha": ws.baseline_tree_sha,
            "diff_truncated": False,
        },
    )
    (rdir / "diff.patch").write_bytes(diff.patch_bytes)

    sandbox_log = tmp_path / "sandbox_args.json"
    sandbox_script = tmp_path / "fake_sandbox.py"
    sandbox_script.write_text(
        f"#!{sys.executable}\n"
        "import json, subprocess, sys\n"
        "args = sys.argv[1:]\n"
        f"open({str(sandbox_log)!r}, 'w').write(json.dumps(args))\n"
        "sep = args.index('--')\n"
        "cmd = args[sep + 1:]\n"
        "raise SystemExit(subprocess.call(cmd))\n"
    )
    sandbox_script.chmod(sandbox_script.stat().st_mode | stat.S_IEXEC)

    task = TaskSpec(name="t1", prompt="p")
    grader = GraderSpec(
        name="sandbox_grader",
        checks=(
            CheckSpec(
                name="sandboxed",
                type="exec",
                layer="outcome",
                needs_workspace=True,
                use_sandbox=True,
                # No single quotes: on Windows the `sh` of Git takes them out.
                config={"cmd": f"{sys.executable} -c \"print(1)\""},
            ),
            CheckSpec(
                name="unsandboxed",
                type="exec",
                layer="outcome",
                needs_workspace=True,
                use_sandbox=False,
                config={"cmd": f"{sys.executable} -c \"print('ok')\""},
            ),
        ),
    )

    grade, action = grade_run(rdir, run, task, grader, sandbox=sandbox_script)
    assert action == "graded"
    assert grade.verdict == "pass"
    logged = json.loads(sandbox_log.read_text())
    assert logged[:2] == ["--mode", "checker"]

    # Running only use_sandbox=False must not invoke the sandbox wrapper
    sandbox_log.unlink()
    grader_unsandboxed = GraderSpec(
        name="unsandboxed_only",
        checks=(grader.checks[1],),
    )
    grade2, _ = grade_run(rdir, run, task, grader_unsandboxed, sandbox=sandbox_script)
    assert grade2.verdict == "pass"
    assert not sandbox_log.exists()


def _sandbox_like_a_container(tmp_path: Path, *, without: Path | None = None) -> tuple[Path, Path]:
    """A wrapper that starts the command in the workspace, as the Docker and Incus ones
    do, and logs what the workspace held. ``without`` is a file the sandbox lacks."""
    log = tmp_path / "sandbox_workspace.json"
    wrapper = tmp_path / "container_sandbox.py"
    wrapper.write_text(
        f"#!{sys.executable}\n"
        "import json, os, subprocess, sys\n"
        "args = sys.argv[1:]\n"
        "workspace = args[args.index('--workspace') + 1]\n"
        f"with open({str(log)!r}, 'a') as f:\n"
        "    f.write(json.dumps({'workspace': workspace, 'holds': os.listdir(workspace)}) + '\\n')\n"
        f"without = {str(without) if without else None!r}\n"
        "if without:\n"
        "    os.rename(without, without + '.outside')\n"
        "try:\n"
        "    code = subprocess.call(\n"
        "        args[args.index('--') + 1:],\n"
        "        cwd=workspace,\n"
        "        env={**os.environ, 'SIFT_WORKSPACE': workspace},\n"
        "    )\n"
        "finally:\n"
        "    if without:\n"
        "        os.rename(without + '.outside', without)\n"
        "raise SystemExit(code)\n"
    )
    wrapper.chmod(wrapper.stat().st_mode | stat.S_IEXEC)
    return wrapper, log


@pytest.mark.parametrize("check_type", ["exec", "command"])
def test_a_check_that_needs_no_workspace_still_runs_in_the_sandbox(
    tmp_path: Path, check_type: str
):
    # No workspace is recorded, so nothing could be rebuilt for the sandbox.
    rdir, run = _make_run(tmp_path)
    wrapper, log = _sandbox_like_a_container(tmp_path)
    # Reads a trial file by its name alone, as a check does outside a sandbox, and
    # leaves a file and a folder tree too deep for Python 3.11 to remove.
    leaves_a_file = (
        f"{sys.executable} -c \"import os; open('output.txt').close(); "
        "os.chdir(os.environ['SIFT_WORKSPACE']); open('left-behind', 'w').close(); "
        "[(os.mkdir('d'), os.chdir('d')) for _ in range(1100)]\""
    )
    grader = GraderSpec(
        name="g",
        checks=tuple(
            CheckSpec(
                name=name,
                type=check_type,
                layer="outcome",
                needs_workspace=False,
                config={"cmd": leaves_a_file},
            )
            for name in ("first", "second")
        ),
    )

    grade, _ = grade_run(rdir, run, TaskSpec(name="t1", prompt="p"), grader, sandbox=wrapper)

    assert grade.verdict == "pass", [check.notes for check in grade.checks]
    first, second = (json.loads(line) for line in log.read_text().splitlines())
    # The second check does not get the folder the first one wrote in.
    assert first["holds"] == [] and second["holds"] == []
    assert first["workspace"] != second["workspace"]
    if sys.version_info >= (3, 12):
        assert not Path(first["workspace"]).exists()
    else:
        # Python 3.11 cannot remove the tree, and sift leaves it without an error.
        subprocess.run(["rm", "-rf", first["workspace"], second["workspace"]], check=True)


@pytest.mark.parametrize("check_type", ["exec", "command"])
def test_a_script_the_sandbox_does_not_hold_is_an_error_not_the_agents_failure(
    tmp_path: Path, check_type: str
):
    rdir, run = _make_run(tmp_path)
    script = tmp_path / "check_api.py"
    script.write_text("raise SystemExit(0)\n")
    wrapper, _ = _sandbox_like_a_container(tmp_path, without=script)
    grader = GraderSpec(
        name="g",
        checks=(
            CheckSpec(
                name="mine",
                type=check_type,
                layer="outcome",
                needs_workspace=False,
                # Python exits 2 for a script that is not there: `uncertain` from an
                # exec check, and a failure from a command check.
                config={"cmd": f"{sys.executable} {script}"},
            ),
        ),
    )

    grade, _ = grade_run(rdir, run, TaskSpec(name="t1", prompt="p"), grader, sandbox=wrapper)

    (check,) = grade.checks
    assert check.verdict == "error"
    assert str(script) in check.notes and "use_sandbox = false" in check.notes


def test_a_sandbox_that_cannot_start_the_checker_says_what_to_change(tmp_path: Path):
    rdir, run = _make_run(tmp_path)
    wrapper = tmp_path / "sandbox_without_the_script.py"
    wrapper.write_text(f"#!{sys.executable}\nraise SystemExit(127)\n")
    wrapper.chmod(wrapper.stat().st_mode | stat.S_IEXEC)
    grader = GraderSpec(
        name="g",
        checks=(
            CheckSpec(name="mine", type="exec", layer="outcome", config={"cmd": "checker.py"}),
        ),
    )

    grade, _ = grade_run(rdir, run, TaskSpec(name="t1", prompt="p"), grader, sandbox=wrapper)

    (check,) = grade.checks
    assert check.verdict == "error"
    assert "use_sandbox = false" in check.notes


def test_exec_error_handling_and_ambient_env_scrubbing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("SIFT_WORKSPACE", "/leaked/workspace")
    monkeypatch.setenv("SIFT_PASSTHROUGH_ENV", "LEAKED_KEY")

    bad_json_metrics = tmp_path / "bad_metrics.py"
    bad_json_metrics.write_text(
        f"#!{sys.executable}\n"
        "import json\n"
        "print(json.dumps({'verdict': 'pass', 'metrics': 'bad'}))\n"
    )
    bad_json_metrics.chmod(bad_json_metrics.stat().st_mode | stat.S_IEXEC)

    bad_json_details = tmp_path / "bad_details.py"
    bad_json_details.write_text(
        f"#!{sys.executable}\n"
        "import json\n"
        "print(json.dumps({'verdict': 'pass', 'details': [1, 2]}))\n"
    )
    bad_json_details.chmod(bad_json_details.stat().st_mode | stat.S_IEXEC)

    env_probe = tmp_path / "env_probe.py"
    env_probe.write_text(
        f"#!{sys.executable}\n"
        "import json, os\n"
        "assert 'SIFT_WORKSPACE' not in os.environ\n"
        "assert 'SIFT_PASSTHROUGH_ENV' not in os.environ\n"
        "print(json.dumps({'verdict': 'pass'}))\n"
    )
    env_probe.chmod(env_probe.stat().st_mode | stat.S_IEXEC)

    rdir, run = _make_run(tmp_path, output="hello")
    task = TaskSpec(name="t1", prompt="p")
    grader = GraderSpec(
        name="err_grader",
        checks=(
            CheckSpec(name="non_str_cmd", type="exec", layer="outcome", config={"cmd": 123}),
            CheckSpec(name="bad_shlex", type="exec", layer="outcome", config={"cmd": "echo 'unterminated"}),
            CheckSpec(
                name="missing_bin",
                type="exec",
                layer="outcome",
                config={"cmd": "/nonexistent-sift-checker-binary-xyz"},
            ),
            CheckSpec(
                name="bad_metrics",
                type="exec",
                layer="outcome",
                config={"cmd": str(bad_json_metrics)},
            ),
            CheckSpec(
                name="bad_details",
                type="exec",
                layer="outcome",
                config={"cmd": str(bad_json_details)},
            ),
            CheckSpec(
                name="clean_env",
                type="exec",
                layer="outcome",
                config={"cmd": str(env_probe)},
            ),
        ),
    )

    grade, action = grade_run(rdir, run, task, grader)
    assert action == "graded"
    by_name = {c.name: c for c in grade.checks}
    assert by_name["non_str_cmd"].verdict == "error"
    assert by_name["bad_shlex"].verdict == "error"
    assert by_name["missing_bin"].verdict == "error"
    assert by_name["bad_metrics"].verdict == "error"
    assert by_name["bad_details"].verdict == "error"
    assert by_name["clean_env"].verdict == "pass"
    assert grade.verdict == "error"


def test_grader_without_checks_fails_closed(tmp_path: Path):
    empty_grader = GraderSpec(name="empty", checks=())
    task = TaskSpec(name="t1", prompt="p")

    rdir_ok, run_ok = _make_run(tmp_path, status="ok", subdir=tmp_path / "ok_run")
    grade_ok, action_ok = grade_run(rdir_ok, run_ok, task, empty_grader)
    assert action_ok == "graded"
    assert grade_ok.verdict == "error"
    assert grade_ok.checker_errors == ["grader has zero checks"]
    assert read_grade(rdir_ok, "empty") == grade_ok

    rdir_err, run_err = _make_run(tmp_path, status="agent_error", subdir=tmp_path / "err_run")
    grade_err, action_err = grade_run(rdir_err, run_err, task, empty_grader)
    assert action_err == "graded"
    assert grade_err.verdict == "fail"
    assert grade_err.checker_errors == ["grader has zero checks"]


def test_regrade_is_atomic_and_fixes_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    import sift_eval.grader as grader_mod

    fixture = tmp_path / "fixture"
    fixture.mkdir()
    (fixture / "hello.txt").write_text("hi\n", encoding="utf-8")
    ws = provision_workspace(str(fixture), ignore_globs=())
    diff = capture_diff(ws, max_diff_bytes=1024 * 1024)
    ws.remove()

    rdir, run = _make_run(
        tmp_path,
        output="hello",
        workspace={
            "source": str(fixture),
            "baseline_tree_sha": ws.baseline_tree_sha,
            "diff_truncated": False,
        },
    )
    (rdir / "diff.patch").write_bytes(diff.patch_bytes)

    task = TaskSpec(name="t1", prompt="p")
    grader_v1 = GraderSpec(
        name="default",
        checks=(
            CheckSpec(
                name="cmd_ok",
                type="command",
                layer="outcome",
                needs_workspace=True,
                config={"cmd": f"{sys.executable} -c \"print('v1-ok')\"", "stdout_contains": "v1-ok"},
            ),
        ),
    )
    grade1, action1 = grade_run(rdir, run, task, grader_v1)
    assert action1 == "graded"
    assert grade1.verdict == "pass"
    # Recorded artifact log path must point to the real final grade_dir/artifacts path, not staging
    log_path = Path(grade1.checks[0].details["log"])
    assert log_path == rdir / "grades" / "default" / "artifacts" / "cmd_ok.log"
    assert log_path.is_file()
    assert "v1-ok" in log_path.read_text(encoding="utf-8")

    # Simulate an unexpected crash mid-regrade -> existing grade.json and artifacts stay intact
    def _boom(_chk, _ctx):
        raise RuntimeError("unexpected checker crash")

    monkeypatch.setattr(grader_mod, "run_builtin_check", _boom)
    grader_v2 = GraderSpec(
        name="default",
        checks=(
            CheckSpec(name="out", type="output", layer="outcome", config={"contains": "hello"}),
        ),
    )
    with pytest.raises(RuntimeError, match="unexpected checker crash"):
        grade_run(rdir, run, task, grader_v2, regrade=True)

    preserved = read_grade(rdir, "default")
    assert preserved == grade1
    assert log_path.is_file()
    # No leftover staging directories
    assert [p.name for p in (rdir / "grades").iterdir() if p.is_dir()] == ["default"]

