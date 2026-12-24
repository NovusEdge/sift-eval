from __future__ import annotations

import json
import os
import secrets
import shutil
from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path

from sift_eval.checkers import (
    CheckContext,
    build_checker_env,
    error_result,
    prepare_command,
    run_builtin_check,
)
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
from sift_eval.proc import run_process
from sift_eval.store import (
    GRADES_LOCK_NAME,
    compute_grader_hash,
    discover_runs,
    read_grade,
    trial_grades_lock,
    utc_now_iso,
    write_grade_to_dir,
)
from sift_eval.verdict import graded_verdict
from sift_eval.workspace import MaterializeError, materialize_for_grading

_EXEC_EXIT_OUTCOMES: dict[int, tuple[str, float | None]] = {
    0: ("pass", 1.0),
    1: ("fail", 0.0),
    2: ("uncertain", None),
}


@dataclass
class GradeSummary:
    graded: int
    skipped_current: int
    stale_detected: int
    skipped_infra: int
    results: list[tuple[Path, GradeRecord]]


def _run_exec_check(check: CheckSpec, ctx: CheckContext) -> CheckResult:
    prepared = prepare_command(check, ctx, "exec")
    if isinstance(prepared, CheckResult):
        return prepared
    argv, cwd = prepared

    env = build_checker_env(ctx)
    env["SIFT_GRADE_DIR"] = str(ctx.grade_artifacts_dir.parent)
    env["SIFT_TASK_JSON"] = json.dumps(ctx.task.to_dict(), sort_keys=True)
    env["SIFT_CHECK_JSON"] = json.dumps(check.to_dict(), sort_keys=True)

    try:
        proc = run_process(argv, cwd=cwd, env=env, timeout_secs=check.timeout_secs)
    except OSError as exc:
        return error_result(check, f"Failed to execute exec checker: {exc}")
    if proc.timed_out:
        return error_result(check, f"exec checker timed out after {check.timeout_secs}s")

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
                    return error_result(
                        check,
                        "exec checker returned malformed JSON: 'metrics' and 'details' must be objects",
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

    verdict, score = _EXEC_EXIT_OUTCOMES.get(proc.exit_code, ("error", None))
    notes = stdout or proc.stderr.strip() or f"exit_code={proc.exit_code}"
    return CheckResult(
        name=check.name,
        type=check.type,
        layer=check.layer,
        verdict=verdict,
        score=score,
        metrics={"exit_code": proc.exit_code},
        notes=notes[:1000],
    )


_JUDGE_CHECK_TYPES = frozenset({"decision_model"})
# The files of a trial that checks grade from. A check that runs a command runs the
# agent's code (its tests, its build) with this folder's path in SIFT_RUN_DIR: a `command`
# check emptied trace.jsonl that way, and the `trajectory` check after it passed.
_TRIAL_RECORD_FILES = (
    "run.json",
    "output.txt",
    "diff.patch",
    "trace.jsonl",
    "stdout.txt",
    "stderr.txt",
)
_CHECK_TYPES_THAT_RUN_NO_COMMAND = frozenset(
    {"diff_guard", "trajectory", "output", "decision_model"}
)
_NOT_A_READABLE_FILE = object()


def _record_file_state(path: Path) -> object:
    """(is a link, bytes) for a file, None when nothing is there, and a marker for a
    folder or a file that cannot be read."""
    try:
        if path.is_file():
            return path.is_symlink(), path.read_bytes()
    except OSError:
        return _NOT_A_READABLE_FILE
    return _NOT_A_READABLE_FILE if path.is_symlink() or path.exists() else None


def _read_trial_record(run_dir: Path) -> dict[str, object]:
    return {name: _record_file_state(run_dir / name) for name in _TRIAL_RECORD_FILES}


def _restore_trial_record(run_dir: Path, saved: dict[str, object]) -> list[str]:
    """Put back every record file that changed since `saved` was read, and name them.

    A file comes back as a plain file with the bytes it had, also where it was a link:
    a check that wrote through the link changed what the next check reads all the same.
    `saved` then holds the plain file, so the next comparison is against what is there.
    """
    changed: list[str] = []
    for name, state in saved.items():
        path = run_dir / name
        if state is _NOT_A_READABLE_FILE or _record_file_state(path) == state:
            continue
        changed.append(name)
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)
        else:
            path.unlink(missing_ok=True)
        if isinstance(state, tuple):
            path.write_bytes(state[1])
            saved[name] = (False, state[1])
    return changed


_A_FOLDER = object()


def _read_grades_tree(grades_root: Path, staging_name: str) -> dict[str, object]:
    """What is under the trial's grades folder, by path below it: a folder, or a file's
    state as `_record_file_state` gives it.

    Left out are the lock and this grading's own staging folder, where its checks write
    their artifacts.
    """
    # ponytail: every file's bytes are held in memory for the length of the grading;
    # compare sizes and hashes instead if a grader's artifacts grow past a few megabytes.
    tree: dict[str, object] = {}
    for folder, subfolders, files in os.walk(grades_root):
        if Path(folder) == grades_root:
            subfolders[:] = [name for name in subfolders if name != staging_name]
            files[:] = [name for name in files if name != GRADES_LOCK_NAME]
        for name in (*subfolders, *files):
            path = Path(folder) / name
            is_real_folder = path.is_dir() and not path.is_symlink()
            state = _A_FOLDER if is_real_folder else _record_file_state(path)
            if state is not None:
                tree[path.relative_to(grades_root).as_posix()] = state
    return tree


def _restore_grades_tree(
    grades_root: Path, saved: dict[str, object], staging_name: str
) -> list[str]:
    """Remove what appeared under the grades folder since `saved` was read, put back
    what changed or went, and name the files.

    The caller holds the trial's grades lock, so nothing but a check's command wrote there.
    """
    if grades_root.is_symlink() or not grades_root.is_dir():
        # Walking a link would compare, and then delete, files of the folder it points to.
        grades_root.unlink(missing_ok=True)
        grades_root.mkdir()
    found = _read_grades_tree(grades_root, staging_name)
    differing = sorted(
        (
            below
            for below in saved.keys() | found.keys()
            if saved.get(below) != found.get(below)
            and saved.get(below) is not _NOT_A_READABLE_FILE
        ),
        key=lambda below: below.count("/"),
    )
    # A folder before what is in it: once a link that took a folder's place is gone, the
    # paths below it name nothing, where removing them first would reach through the link.
    for below in differing:
        path = grades_root / below
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)
        else:
            path.unlink(missing_ok=True)
    for below in differing:
        state = saved.get(below)
        if state is _A_FOLDER:
            (grades_root / below).mkdir()
        elif isinstance(state, tuple):
            (grades_root / below).write_bytes(state[1])
            saved[below] = (False, state[1])
    return sorted(
        f"grades/{below}"
        for below in differing
        if _A_FOLDER not in (saved.get(below), found.get(below))
    )


def _combine_grade_verdict(run_status: str, checks: list[CheckResult]) -> tuple[str, list[str]]:
    if not checks:
        checker_errors = ["grader has zero checks"]
        return ("fail" if run_status == "agent_error" else "error"), checker_errors
    checks = [c for c in checks if c.counted]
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


def _unstage_artifact_paths(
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
    all_checks: bool = False,
) -> tuple[GradeRecord, str]:
    """Grade one trial and write grade.json.

    Once a required check fails, the verdict is settled, but the remaining checks still run
    so that every trial has an answer from every check. Their results are marked
    ``counted=False``. Judge checks are the exception: they cost a model call, so after a
    required failure they are skipped unless ``all_checks`` is set.
    """
    grader_hash, hash_inputs = compute_grader_hash(grader, task=task)

    def saved_grade() -> tuple[GradeRecord, str] | None:
        existing = None if regrade else read_grade(run_dir, grader.name)
        if existing is None:
            return None
        return existing, "current" if existing.grader_hash == grader_hash else "stale"

    # A pass over trials that are all graded takes no lock, so it never refuses a review.
    if (saved := saved_grade()) is not None:
        return saved
    with trial_grades_lock(run_dir):
        # Another `sift grade` may have graded the trial while this one waited.
        if (saved := saved_grade()) is not None:
            return saved
        return _grade_locked_trial(
            run_dir,
            run,
            task,
            grader,
            grader_hash,
            hash_inputs,
            sandbox=sandbox,
            passthrough_env=passthrough_env,
            config_env=config_env,
            all_checks=all_checks,
        )


def _grade_locked_trial(
    run_dir: Path,
    run: RunRecord,
    task: TaskSpec,
    grader: GraderSpec,
    grader_hash: str,
    hash_inputs: dict[str, object],
    *,
    sandbox: Path | None,
    passthrough_env: Sequence[str],
    config_env: Mapping[str, str] | None,
    all_checks: bool,
) -> tuple[GradeRecord, str]:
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
    required_failed = False

    def record(chk: CheckSpec, res: CheckResult) -> None:
        nonlocal required_failed
        res.counted = not required_failed
        results.append(res)
        if chk.required and res.verdict in ("fail", "error"):
            required_failed = True

    runs_a_command = any(c.type not in _CHECK_TYPES_THAT_RUN_NO_COMMAND for c in grader.checks)
    trial_record = _read_trial_record(run_dir) if runs_a_command else {}
    saved_grades = _read_grades_tree(grades_root, staging_dir.name) if runs_a_command else None

    try:
        try:
            for chk in grader.checks:
                if required_failed and chk.type in _JUDGE_CHECK_TYPES and not all_checks:
                    record(
                        chk,
                        CheckResult(
                            name=chk.name,
                            type=chk.type,
                            layer=chk.layer,
                            verdict="skipped",
                            notes="judge call skipped after required check failure; --all-checks runs it",
                        ),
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
                        record(chk, res)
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
                        record(chk, error_result(chk, materialize_err))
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
                changed: list[str] = []
                restore_error: OSError | None = None
                try:
                    if chk.type == "exec":
                        res = _run_exec_check(chk, ctx)
                    else:
                        res = run_builtin_check(chk, ctx)
                finally:
                    # Before the next check reads the record, and so a later regrade
                    # does too. Also when the person stops the grading during a check.
                    try:
                        changed = _restore_trial_record(run_dir, trial_record)
                        if saved_grades is not None:
                            changed += _restore_grades_tree(
                                grades_root, saved_grades, staging_dir.name
                            )
                    except OSError as exc:
                        restore_error = exc
                if restore_error is not None:
                    res = error_result(
                        chk,
                        "this check's command left the trial folder in a state sift could "
                        f"not put back: {restore_error}",
                    )
                elif changed:
                    res.details = {**res.details, "trial_record_restored": changed}
                    res.notes = "; ".join(
                        note
                        for note in (
                            res.notes,
                            f"this check's command changed {', '.join(changed)} in the trial "
                            "folder, and sift put back what was there before the check",
                        )
                        if note
                    )
                record(chk, res)
        finally:
            if materialized_ws is not None:
                shutil.rmtree(materialized_ws, ignore_errors=True)

        _unstage_artifact_paths(results, staging_dir, grade_dir)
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
            graded_verdict=graded_verdict(
                run.status,
                results,
                exit_code=run.exit_code,
                timed_out=run.timed_out,
                outcome_of=grader.outcome_of(),
                outcomes=grader.declared_outcomes(),
            ),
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
    all_checks: bool = False,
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
        task = suite.tasks.get(run.task) or TaskSpec.from_snapshot(run.task, run.task_snapshot)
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
            all_checks=all_checks,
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
