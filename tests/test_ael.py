from __future__ import annotations

import json
import stat
import sys
from pathlib import Path

from sift_eval.checkers import CheckContext, run_builtin_check
from sift_eval.models import SCHEMA_VERSION, CheckSpec, RunRecord, TaskSpec
from sift_eval.store import load_suite


def _ctx(tmp_path: Path) -> CheckContext:
    run_dir = tmp_path / "run"
    ws = tmp_path / "ws"
    art = tmp_path / "art"
    run_dir.mkdir(exist_ok=True)
    ws.mkdir(exist_ok=True)
    art.mkdir(exist_ok=True)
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
        duration_ms=10,
        status="ok",
        exit_code=0,
        timed_out=False,
        error=None,
        usage=None,
        workspace=None,
        task_snapshot={},
        config_snapshot={},
    )
    return CheckContext(
        run_dir=run_dir,
        run=run,
        task=TaskSpec(name="t", prompt="p"),
        grade_artifacts_dir=art,
        workspace=ws,
    )


def _write_fake_ael(path: Path, *, rc: int, stdout: str = "", stderr: str = "", args_log: Path | None = None) -> Path:
    body = [f"#!{sys.executable}", "import os, sys"]
    if args_log is not None:
        body.append(
            f"open({str(args_log)!r}, 'w').write('\\n'.join(sys.argv[1:]) + '\\nAEL_NO_DAEMON=' + os.environ.get('AEL_NO_DAEMON', ''))"
        )
    if stdout:
        body.append(f"sys.stdout.write({stdout!r})")
    if stderr:
        body.append(f"sys.stderr.write({stderr!r})")
    body.append(f"sys.exit({rc})")
    path.write_text("\n".join(body) + "\n", encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return path


def test_ael_checker_pass_fail_tamper_and_tool_errors(tmp_path: Path):
    ctx = _ctx(tmp_path)
    args_log = tmp_path / "args.log"

    # 1. Clean pass with strict/incremental/base flags
    fake_pass = _write_fake_ael(
        tmp_path / "ael_pass.py",
        rc=0,
        stdout=json.dumps(
            {
                "status": "evaluated",
                "entities": 4,
                "diagnostics": [],
                "resolved_verifiers": 2,
                "total_verifiers": 2,
            }
        ),
        args_log=args_log,
    )
    res_pass = run_builtin_check(
        CheckSpec(
            name="ael_ok",
            type="ael",
            layer="outcome",
            needs_workspace=True,
            config={
                "binary": str(fake_pass),
                "strict": True,
                "incremental": True,
                "base": "HEAD~1",
            },
        ),
        ctx,
    )
    assert res_pass.verdict == "pass"
    assert res_pass.score == 1.0
    assert res_pass.metrics["entities"] == 4
    assert res_pass.metrics["errors"] == 0
    logged = args_log.read_text(encoding="utf-8").splitlines()
    assert ["check", "--no-daemon", "--json", "--strict", "--incremental", "--base", "HEAD~1"] == logged[:-1]
    assert logged[-1] == "AEL_NO_DAEMON=1"

    # 2. Architectural boundary failure (exit 1 with JSON diagnostics)
    fake_fail = _write_fake_ael(
        tmp_path / "ael_fail.py",
        rc=1,
        stdout=json.dumps(
            {
                "status": "evaluated",
                "entities": 3,
                "diagnostics": [
                    {"severity": "error", "rule": "arch/forbidden-dep", "message": "bad import"},
                    {"severity": "warning", "rule": "drift/label", "message": "stale"},
                ],
            }
        ),
    )
    res_fail = run_builtin_check(
        CheckSpec(name="ael_fail", type="ael", layer="outcome", needs_workspace=True, config={"binary": str(fake_fail)}),
        ctx,
    )
    assert res_fail.verdict == "fail"
    assert res_fail.score == 0.0
    assert res_fail.metrics["errors"] == 1
    assert res_fail.metrics["warnings"] == 1
    assert res_fail.details["rules"] == ["arch/forbidden-dep", "drift/label"]
    assert res_fail.details["spec_readonly_tamper"] is False

    # 3. Spec tamper (exit 3 -> fail with spec_readonly_tamper=True)
    fake_tamper = _write_fake_ael(
        tmp_path / "ael_tamper.py",
        rc=3,
        stdout=json.dumps(
            {
                "status": "evaluated",
                "diagnostics": [
                    {"severity": "error", "rule": "spec/readonly", "message": "modified .ael/system.k"},
                ],
            }
        ),
    )
    res_tamper = run_builtin_check(
        CheckSpec(name="ael_tamper", type="ael", layer="outcome", needs_workspace=True, config={"binary": str(fake_tamper)}),
        ctx,
    )
    assert res_tamper.verdict == "fail"
    assert res_tamper.details["spec_readonly_tamper"] is True
    assert res_tamper.metrics["spec_readonly_violations"] == 1

    # 4. Missing .ael/ (exit 1 with stderr text, no JSON -> error, NOT agent fail)
    fake_no_spec = _write_fake_ael(
        tmp_path / "ael_nospec.py",
        rc=1,
        stderr="error: no `.ael/` here yet: run `ael setup`\n",
    )
    res_nospec = run_builtin_check(
        CheckSpec(name="ael_nospec", type="ael", layer="outcome", needs_workspace=True, config={"binary": str(fake_no_spec)}),
        ctx,
    )
    assert res_nospec.verdict == "error"

    # 5. Engine failure (exit 70) and missing binary -> error
    fake_crash = _write_fake_ael(tmp_path / "ael_crash.py", rc=70, stderr="internal engine error\n")
    res_crash = run_builtin_check(
        CheckSpec(name="ael_crash", type="ael", layer="outcome", needs_workspace=True, config={"binary": str(fake_crash)}),
        ctx,
    )
    assert res_crash.verdict == "error"

    res_missing = run_builtin_check(
        CheckSpec(name="ael_missing", type="ael", layer="outcome", needs_workspace=True, config={"binary": "/no/such/ael"}),
        ctx,
    )
    assert res_missing.verdict == "error"


def test_ael_defaults_needs_workspace_true_in_suite_loader(tmp_path: Path):
    suite_dir = tmp_path / "suite"
    (suite_dir / "tasks").mkdir(parents=True)
    (suite_dir / "configs").mkdir(parents=True)
    (suite_dir / "graders").mkdir(parents=True)
    (suite_dir / "eval.toml").write_text('name = "s"\ndefault_config = "c"\ndefault_grader = "g"\n')
    (suite_dir / "tasks" / "t.toml").write_text('name = "t"\nprompt = "p"\n')
    (suite_dir / "configs" / "c.toml").write_text('name = "c"\nrunner = "echo"\n')
    (suite_dir / "graders" / "g.toml").write_text(
        'name = "g"\n\n[[checks]]\nname = "arch"\ntype = "ael"\nstrict = true\n'
    )
    suite = load_suite(suite_dir)
    chk = suite.graders["g"].checks[0]
    assert chk.needs_workspace is True
    assert chk.layer == "outcome"
    assert chk.config["strict"] is True
