from __future__ import annotations

import json
import os
import secrets
import shlex
import shutil
from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path

from sift_eval.checkers import CheckContext, run_builtin_check
from sift_eval.models import (
    DEFAULT_IGNORE_GLOBS,
    SCHEMA_VERSION,
    CheckResult,
    CheckSpec,
    GradeRecord,
    GraderSpec,
    RunRecord,
    SuiteSpec,
    TaskSpec,
)
from sift_eval.proc import build_sandbox_argv, run_process
from sift_eval.store import (
    compute_grader_hash,
    discover_runs,
    read_grade,
    utc_now_iso,
    write_grade_to_dir,
)
from sift_eval.workspace import MaterializeError, materialize_for_grading


@dataclass
class GradeSummary:
    graded: int
    skipped_current: int
    stale_detected: int
    skipped_infra: int
    results: list[tuple[Path, GradeRecord]]


def _run_exec_check(check: CheckSpec, ctx: CheckContext) -> CheckResult:
    raw_cmd_val = check.config.get("cmd")
    cmd_str = raw_cmd_val.strip() if isinstance(raw_cmd_val, str) else ""
    if not cmd_str:
        return CheckResult(
            name=check.name,
            type=check.type,
            layer=check.layer,
            verdict="error",
            notes="exec check missing 'cmd'",
        )
    if check.needs_workspace and ctx.workspace is None:
        return CheckResult(
            name=check.name,
            type=check.type,
            layer=check.layer,
            verdict="error",
            notes="exec check has needs_workspace=true but no workspace is available",
        )

    cwd = ctx.workspace if (check.needs_workspace and ctx.workspace is not None) else ctx.run_dir
    try:
        raw_cmd = shlex.split(cmd_str)
    except ValueError as exc:
        return CheckResult(
            name=check.name,
            type=check.type,
            layer=check.layer,
            verdict="error",
            notes=f"Invalid exec cmd: {exc}",
        )
    if not raw_cmd:
        return CheckResult(
            name=check.name,
            type=check.type,
            layer=check.layer,
            verdict="error",
            notes="exec check missing 'cmd'",
        )

    if ctx.sandbox is not None and check.needs_workspace and check.use_sandbox:
        assert ctx.workspace is not None
        argv = build_sandbox_argv(
            ctx.sandbox,
            mode="checker",
            workspace=ctx.workspace,
            run_dir=ctx.run_dir,
            cmd=raw_cmd,
        )
    else:
        argv = raw_cmd

    env = dict(os.environ)
    if ctx.config_env:
        env.update(ctx.config_env)
    env["SIFT_RUN_DIR"] = str(ctx.run_dir)
    env["SIFT_GRADE_DIR"] = str(ctx.grade_artifacts_dir.parent)
    env["SIFT_TRIAL"] = ctx.run.trial_id
    env["SIFT_TASK_JSON"] = json.dumps(ctx.task.to_dict(), sort_keys=True)
    env["SIFT_CHECK_JSON"] = json.dumps(check.to_dict(), sort_keys=True)
    if ctx.workspace is not None:
        env["SIFT_WORKSPACE"] = str(ctx.workspace)
    else:
        env.pop("SIFT_WORKSPACE", None)
    forward_keys = list(dict.fromkeys([*ctx.passthrough_env, *(ctx.config_env or {}).keys()]))
    if forward_keys:
        env["SIFT_PASSTHROUGH_ENV"] = ",".join(forward_keys)
    else:
        env.pop("SIFT_PASSTHROUGH_ENV", None)

    try:
        proc = run_process(argv, cwd=cwd, env=env, timeout_secs=check.timeout_secs)
    except OSError as exc:
        return CheckResult(
            name=check.name,
            type=check.type,
            layer=check.layer,
            verdict="error",
            notes=f"Failed to execute exec checker: {exc}",
        )
    if proc.timed_out:
        return CheckResult(
            name=check.name,
            type=check.type,
            layer=check.layer,
            verdict="error",
            notes=f"exec checker timed out after {check.timeout_secs}s",
        )

    stdout = proc.stdout.strip()
    if stdout:
        try:
            payload = json.loads(stdout)
            if isinstance(payload, dict) and payload.get("verdict") in (
                "pass",
                "fail",
                "uncertain",
                "error",
            ):
                raw_metrics = payload.get("metrics")
                raw_details = payload.get("details")
                if (raw_metrics is not None and not isinstance(raw_metrics, dict)) or (
                    raw_details is not None and not isinstance(raw_details, dict)
                ):
                    return CheckResult(
                        name=check.name,
                        type=check.type,
                        layer=check.layer,
                        verdict="error",
                        notes="exec checker returned malformed JSON: 'metrics' and 'details' must be objects",
                    )
                return CheckResult(
                    name=check.name,
                    type=check.type,
                    layer=check.layer,
                    verdict=str(payload["verdict"]),
                    score=payload.get("score"),
                    metrics=dict(raw_metrics or {}),
                    notes=str(payload.get("notes") or ""),
                    details=dict(raw_details or {}),
                )
        except json.JSONDecodeError:
            pass

    verdict = "pass" if proc.exit_code == 0 else "fail"
    notes = stdout or proc.stderr.strip() or f"exit_code={proc.exit_code}"
    return CheckResult(
        name=check.name,
        type=check.type,
        layer=check.layer,
        verdict=verdict,
        score=1.0 if verdict == "pass" else 0.0,
        metrics={"exit_code": proc.exit_code},
        notes=notes[:1000],
    )


def _combine_grade_verdict(run_status: str, checks: list[CheckResult]) -> tuple[str, list[str]]:
    if not checks:
        checker_errors = ["grader has zero checks"]
        return ("fail" if run_status == "agent_error" else "error"), checker_errors
    checker_errors = [c.name for c in checks if c.verdict == "error"]
    if run_status == "agent_error":
        return "fail", checker_errors
    if checker_errors:
        return "error", checker_errors
    if any(c.verdict == "fail" for c in checks):
        return "fail", []
    if any(c.verdict == "uncertain" for c in checks):
        return "uncertain", []
    return "pass", []


def _rewrite_staged_artifact_paths(
    results: list[CheckResult], staging_dir: Path, grade_dir: Path
) -> None:
    staging_prefix = str(staging_dir)
    final_prefix = str(grade_dir)
    for res in results:
        for key in ("log", "artifact"):
            val = res.details.get(key)
            if isinstance(val, str) and (
                val == staging_prefix or val.startswith(staging_prefix + os.sep)
            ):
                res.details[key] = final_prefix + val[len(staging_prefix) :]


def _swap_staged_grade_dir(grades_root: Path, grader_name: str, staging_dir: Path, grade_dir: Path) -> None:
    if grade_dir.exists():
        old_dir = grades_root / f".{grader_name}.old-{secrets.token_hex(4)}"
        os.rename(grade_dir, old_dir)
        try:
            os.rename(staging_dir, grade_dir)
        except Exception:
            try:
                os.rename(old_dir, grade_dir)
            except OSError:
                pass
            raise
        shutil.rmtree(old_dir, ignore_errors=True)
    else:
        os.rename(staging_dir, grade_dir)


def grade_run(
    run_dir: Path,
    run: RunRecord,
    task: TaskSpec,
    grader: GraderSpec,
    *,
    sandbox: Path | None = None,
    passthrough_env: Sequence[str] = (),
    config_env: Mapping[str, str] | None = None,
    regrade: bool = False,
) -> tuple[GradeRecord, str]:
    grader_hash, hash_inputs = compute_grader_hash(grader, task_overlay=task.overlay)
    existing = read_grade(run_dir, grader.name)
    if existing is not None and not regrade:
        if existing.grader_hash == grader_hash:
            return existing, "current"
        return existing, "stale"

    grades_root = run_dir / "grades"
    grades_root.mkdir(parents=True, exist_ok=True)
    grade_dir = grades_root / grader.name
    staging_dir = grades_root / f".{grader.name}.staging-{secrets.token_hex(4)}"
    artifacts_dir = staging_dir / "artifacts"
    artifacts_dir.mkdir(parents=True, exist_ok=True)

    materialized_ws: Path | None = None
    materialize_err: str | None = None
    diff_truncated = bool((run.workspace or {}).get("diff_truncated", False))

    results: list[CheckResult] = []
    short_circuited = False

    try:
        try:
            for chk in grader.checks:
                if short_circuited:
                    results.append(
                        CheckResult(
                            name=chk.name,
                            type=chk.type,
                            layer=chk.layer,
                            verdict="skipped",
                            notes="skipped after required check failure",
                        )
                    )
                    continue

                ws_for_check: Path | None = None
                if chk.needs_workspace:
                    if diff_truncated:
                        res = CheckResult(
                            name=chk.name,
                            type=chk.type,
                            layer=chk.layer,
                            verdict="fail",
                            score=0.0,
                            notes="Agent diff truncated (exceeded max_diff_bytes cap)",
                            details={"diff_truncated": True},
                        )
                        results.append(res)
                        if chk.required:
                            short_circuited = True
                        continue
                    if materialized_ws is None and materialize_err is None:
                        ws_meta = run.workspace or {}
                        src = ws_meta.get("source")
                        base_sha = ws_meta.get("baseline_tree_sha")
                        if not src or not base_sha:
                            materialize_err = "Run has no recorded workspace/baseline_tree_sha"
                        else:
                            raw_ignore = run.config_snapshot.get("ignore_globs")
                            ignore_globs = tuple(
                                raw_ignore if raw_ignore is not None else DEFAULT_IGNORE_GLOBS
                            )
                            try:
                                materialized_ws = materialize_for_grading(
                                    str(src),
                                    str(base_sha),
                                    ignore_globs,
                                    run_dir / "diff.patch",
                                    overlay_dir=task.overlay,
                                )
                            except MaterializeError as exc:
                                materialize_err = str(exc)
                    if materialize_err is not None:
                        res = CheckResult(
                            name=chk.name,
                            type=chk.type,
                            layer=chk.layer,
                            verdict="error",
                            notes=materialize_err,
                        )
                        results.append(res)
                        if chk.required:
                            short_circuited = True
                        continue
                    ws_for_check = materialized_ws

                ctx = CheckContext(
                    run_dir=run_dir,
                    run=run,
                    task=task,
                    grade_artifacts_dir=artifacts_dir,
                    workspace=ws_for_check,
                    sandbox=sandbox,
                    passthrough_env=passthrough_env,
                    config_env=config_env,
                )
                if chk.type == "exec":
                    res = _run_exec_check(chk, ctx)
                else:
                    res = run_builtin_check(chk, ctx)
                results.append(res)
                if chk.required and res.verdict in ("fail", "error"):
                    short_circuited = True
        finally:
            if materialized_ws is not None:
                shutil.rmtree(materialized_ws, ignore_errors=True)

        _rewrite_staged_artifact_paths(results, staging_dir, grade_dir)
        verdict, checker_errors = _combine_grade_verdict(run.status, results)
        grade = GradeRecord(
            schema_version=SCHEMA_VERSION,
            grader=grader.name,
            grader_hash=grader_hash,
            hash_inputs=hash_inputs,
            verdict=verdict,
            graded_at=utc_now_iso(),
            run_status=run.status,
            checks=results,
            checker_errors=checker_errors,
        )
        write_grade_to_dir(staging_dir, grader, grade)
        _swap_staged_grade_dir(grades_root, grader.name, staging_dir, grade_dir)
        return grade, "graded"
    except BaseException:
        shutil.rmtree(staging_dir, ignore_errors=True)
        raise


def grade_suite(
    suite: SuiteSpec,
    *,
    grader_name: str | None = None,
    tasks: Sequence[str] | None = None,
    configs: Sequence[str] | None = None,
    regrade: bool = False,
    jobs: int = 1,
) -> GradeSummary:
    gname = grader_name or suite.default_grader
    if gname not in suite.graders:
        raise KeyError(f"Unknown grader {gname!r} in suite {suite.name!r}")
    grader = suite.graders[gname]

    runs, _ = discover_runs(suite.runs_dir, suite.name, tasks=tasks, configs=configs)
    to_grade: list[tuple[Path, RunRecord, TaskSpec]] = []
    skipped_infra = 0
    for rdir, run in runs:
        if run.status == "infra_error":
            skipped_infra += 1
            continue
        task = suite.tasks.get(run.task) or TaskSpec(
            name=run.task,
            prompt=str(run.task_snapshot.get("prompt", "")),
            workspace=run.task_snapshot.get("workspace"),
            immutable_paths=tuple(run.task_snapshot.get("immutable_paths", [])),
            overlay=Path(run.task_snapshot["overlay"])
            if run.task_snapshot.get("overlay")
            else None,
            tags=tuple(run.task_snapshot.get("tags", [])),
            expected=dict(run.task_snapshot.get("expected", {})),
        )
        to_grade.append((rdir, run, task))

    def _one(item: tuple[Path, RunRecord, TaskSpec]) -> tuple[Path, GradeRecord, str]:
        rdir, run, task = item
        cfg = suite.configs.get(run.config)
        sandbox = cfg.sandbox if cfg is not None else None
        passthrough = cfg.passthrough_env if cfg is not None else ()
        cfg_env = cfg.env if cfg is not None else None
        grade, action = grade_run(
            rdir,
            run,
            task,
            grader,
            sandbox=sandbox,
            passthrough_env=passthrough,
            config_env=cfg_env,
            regrade=regrade,
        )
        return rdir, grade, action

    graded = 0
    skipped_current = 0
    stale_detected = 0
    out_results: list[tuple[Path, GradeRecord]] = []

    if jobs <= 1:
        for item in to_grade:
            rdir, grade, action = _one(item)
            out_results.append((rdir, grade))
            if action == "graded":
                graded += 1
            elif action == "current":
                skipped_current += 1
            elif action == "stale":
                stale_detected += 1
    else:
        with ThreadPoolExecutor(max_workers=jobs) as pool:
            futs = [pool.submit(_one, item) for item in to_grade]
            for fut in as_completed(futs):
                rdir, grade, action = fut.result()
                out_results.append((rdir, grade))
                if action == "graded":
                    graded += 1
                elif action == "current":
                    skipped_current += 1
                elif action == "stale":
                    stale_detected += 1

    return GradeSummary(
        graded=graded,
        skipped_current=skipped_current,
        stale_detected=stale_detected,
        skipped_infra=skipped_infra,
        results=out_results,
    )
