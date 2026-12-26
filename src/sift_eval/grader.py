from __future__ import annotations

import json
import os
import secrets
import stat
from collections import Counter, deque
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from sift_eval.checkers import (
    CheckContext,
    build_checker_env,
    error_result,
    prepared_command,
    run_builtin_check,
    runs_in_sandbox,
    what_the_sandbox_lacks,
)
from sift_eval.cross_os import is_folder_itself, remove_folder
from sift_eval.models import (
    SCHEMA_VERSION,
    CheckResult,
    CheckSpec,
    ConfigSpec,
    GradeRecord,
    GraderSpec,
    RunRecord,
    SuiteSpec,
    TaskSpec,
    UnknownNameError,
)
from sift_eval.proc import as_they_end, run_process, worker_pool
from sift_eval.store import (
    atomic_write_json,
    compute_grader_hash,
    discover_runs,
    read_grade,
    remove_whatever_is_at,
    retry_while_in_use,
    set_aside,
    trial_grades_lock,
    utc_now_iso,
    write_grade_to_dir,
)
from sift_eval.verdict import graded_verdict
from sift_eval.workspace import MaterializeError, ignore_globs_of, materialize_for_grading

_EXEC_EXIT_OUTCOMES: dict[int, tuple[str, float | None]] = {
    0: ("pass", 1.0),
    1: ("fail", 0.0),
    2: ("uncertain", None),
}
# What a shell, docker run and incus exec return for a command that cannot be run or found.
_EXIT_CODES_OF_A_COMMAND_NOT_STARTED = (126, 127)


@dataclass
class GradeSummary:
    graded: int
    skipped_current: int
    stale_detected: int
    skipped_infra: int
    results: list[tuple[Path, GradeRecord]]
    warnings: list[str] = field(default_factory=list)


def _run_exec_check(check: CheckSpec, ctx: CheckContext) -> CheckResult:
    env = build_checker_env(ctx)
    env["SIFT_GRADE_DIR"] = str(ctx.grade_artifacts_dir.parent)
    env["SIFT_TASK_JSON"] = json.dumps(ctx.task.to_dict(), sort_keys=True)
    env["SIFT_CHECK_JSON"] = json.dumps(check.to_dict(), sort_keys=True)

    with prepared_command(check, ctx, "exec") as prepared:
        if isinstance(prepared, CheckResult):
            return prepared
        argv, cwd = prepared
        try:
            proc = run_process(argv, cwd=cwd, env=env, timeout_secs=check.timeout_secs)
        except OSError as exc:
            return error_result(check, f"Failed to execute exec checker: {exc}")
    if proc.timed_out:
        return error_result(check, f"exec checker timed out after {check.timeout_secs}s")
    lacking = what_the_sandbox_lacks(check, ctx, proc.exit_code, proc.stderr)
    if lacking is not None:
        return error_result(check, lacking)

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
    if proc.exit_code in _EXIT_CODES_OF_A_COMMAND_NOT_STARTED and runs_in_sandbox(check, ctx):
        # Put first: notes are cut at 1000 characters.
        notes = (
            f"exit code {proc.exit_code} from the sandbox: it may not hold the checker's "
            "script, which is a file of the eval. Make the script reachable in the "
            f"sandbox, or set use_sandbox = false on this check. {notes}"
        )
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
    {"diff_guard", "trajectory", "output", "decision_model", "overlay_guard", "eval_guard"}
)
_NOT_A_READABLE_FILE = object()


def checks_outside_sandbox_warning(grader: GraderSpec, cfgs: Sequence[ConfigSpec]) -> str | None:
    """A check's command can run what the agent wrote: its tests, or a file an ``exec``
    script takes from the diff. With ``use_sandbox = false`` that happens on the person's
    machine, though the agent itself was kept in a sandbox."""
    opted_out = [
        check.name
        for check in grader.checks
        if not check.use_sandbox and check.type not in _CHECK_TYPES_THAT_RUN_NO_COMMAND
    ]
    sandboxed = sorted(cfg.name for cfg in cfgs if cfg.sandbox is not None)
    if not opted_out or not sandboxed:
        return None
    return (
        f"{', '.join(opted_out)} of grader {grader.name} set use_sandbox = false, so their "
        f"commands run on this machine and not in the sandbox of {', '.join(sandboxed)}"
    )


def _checks_for_the_sandbox(grader: GraderSpec) -> list[str]:
    return [
        check.name
        for check in grader.checks
        if check.use_sandbox and check.type not in _CHECK_TYPES_THAT_RUN_NO_COMMAND
    ]


def _lost_sandbox(suite: SuiteSpec, run: RunRecord) -> str | None:
    """Why a check's command cannot run for this trial, or None when it can.

    The path in `run.json` is not used instead. A program that sift starts on this machine
    is named by the eval, not by a file in a trial folder.
    """
    if run.config in suite.configs or not run.config_snapshot.get("sandbox"):
        return None
    return (
        f"not run: the trial ran in the sandbox of config {run.config}, which is no longer in "
        "the eval, and this check's command can run what the agent wrote. Put the config back "
        f"and run `sift grade --regrade -c {run.config}`"
    )


def _removed_config_warnings(
    suite: SuiteSpec, grader: GraderSpec, graded: Sequence[RunRecord]
) -> list[str]:
    sandboxed = _checks_for_the_sandbox(grader)
    trials_not_checked = Counter(run.config for run in graded if _lost_sandbox(suite, run))
    warnings = []
    if sandboxed and trials_not_checked:
        counts = ", ".join(f"{name} ({n})" for name, n in sorted(trials_not_checked.items()))
        warnings.append(
            f"{', '.join(sandboxed)} did not run and ended as error for trials whose config is "
            f"no longer in the eval, because its sandbox is not known: {counts}. Put the "
            "config back and run `sift grade --regrade -c NAME`"
        )
    if any(check.type not in _CHECK_TYPES_THAT_RUN_NO_COMMAND for check in grader.checks):
        for name, variables in sorted(
            {
                run.config: ", ".join(run.config_snapshot.get("env_keys") or ())
                for run in graded
                if run.config not in suite.configs and not _lost_sandbox(suite, run)
            }.items()
        ):
            if variables:
                warnings.append(
                    f"config {name} is no longer in the eval, so checks of its trials ran "
                    f"without the variables of its [env]: {variables}"
                )
    return warnings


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
        remove_whatever_is_at(path)
        if isinstance(state, tuple):
            path.write_bytes(state[1])
            saved[name] = (False, state[1])
    return changed


_A_FOLDER = object()


_NOT_AS_SAVED = object()


def _is_real_folder(path: Path) -> bool:
    # By lstat, and False on any error: up to Python 3.13, Path.is_dir() raises for a
    # link to a path the user may not look at, which a check's command can leave.
    try:
        return is_folder_itself(os.lstat(path))
    except OSError:
        return False


def _read_grades_tree(
    grades_root: Path, staging_name: str, saved: dict[str, object] | None = None
) -> dict[str, object]:
    """What is under the trial's grades folder, by path below it: `_A_FOLDER`, a plain
    file's bytes, a link's target as text, or `_NOT_A_READABLE_FILE` for a special file.
    This grading's own staging folder is left out.

    A file's bytes are held only up to `_MOST_BYTES_HELD_OF_A_FILE`, and all of them up
    to `_MOST_BYTES_HELD`: an artifact that an earlier command left, such as a sparse
    file of 4 TB, would otherwise end every later grading of the trial with MemoryError.
    A file past either limit is held as `_file_identity`, which tells whether it
    changed and cannot write it again.

    With `saved`, the folder is read after a check's command, to compare it with `saved`,
    and the command must not decide how much work that is. A folder `saved` does not
    have is not entered and a file is read only at the size `saved` has for it, as 3,000
    nested folders ended the grading with RecursionError. Those entries are
    `_NOT_AS_SAVED`, and so is whatever cannot be listed or read, which may hold anything.
    """
    unreadable = _NOT_A_READABLE_FILE if saved is None else _NOT_AS_SAVED
    tree: dict[str, object] = {}
    bytes_held = 0
    # A folder's files before the folders in it: every grader's grade is read before
    # any artifact, while there is room to hold it.
    folders = deque([""])
    while folders:
        folder = folders.popleft()
        try:
            names = os.listdir(grades_root / folder)
        except OSError:
            # `chmod 0311` on the folder hid a planted grade from os.walk, which skips
            # what it cannot list.
            tree[folder.rstrip("/")] = unreadable
            continue
        if folder == "":
            # Reviews first: they are the one thing here that sift cannot make again.
            names.sort(key=lambda name: name != "_human")
        for name in names:
            below = folder + name
            if below == staging_name:
                continue
            before = None if saved is None else saved.get(below)
            try:
                status = os.lstat(grades_root / below)
                if is_folder_itself(status):
                    tree[below] = _A_FOLDER
                    if saved is None or before is _A_FOLDER:
                        folders.append(f"{below}/")
                elif stat.S_ISLNK(status.st_mode):
                    # By its target: a checker's artifacts may hold a link such as
                    # `latest -> run1`, and one that is as it was is no change.
                    tree[below] = os.readlink(grades_root / below)
                elif not stat.S_ISREG(status.st_mode):
                    tree[below] = _NOT_A_READABLE_FILE
                elif saved is None:
                    fits = (
                        status.st_size <= _MOST_BYTES_HELD_OF_A_FILE
                        and bytes_held + status.st_size <= _MOST_BYTES_HELD
                    )
                    if fits:
                        tree[below] = (grades_root / below).read_bytes()
                        bytes_held += status.st_size
                    else:
                        tree[below] = _file_identity(status)
                elif isinstance(before, bytes) and status.st_size == len(before):
                    tree[below] = (grades_root / below).read_bytes()
                elif isinstance(before, tuple):
                    tree[below] = _file_identity(status)
                else:
                    tree[below] = _NOT_AS_SAVED
            except OSError:
                tree[below] = unreadable
    return tree


_FILES_OF_A_GRADE = ("grade.json", "grader.json")
_MOST_CHANGES_NAMED = 20
_MOST_BYTES_HELD_OF_A_FILE = 1 << 20
_MOST_BYTES_HELD = 64 << 20


def _file_identity(status: os.stat_result) -> tuple[int, int, int, int]:
    # The change time is the part a command cannot set back: any write, also one that
    # keeps the size and restores the modification time, moves it.
    return status.st_ino, status.st_size, status.st_mtime_ns, status.st_ctime_ns


def _make_writable(folder: Path) -> None:
    """Give the user every right on a folder, where sift can. A command can hand the
    folder to another user id through a user namespace, and then it cannot."""
    try:
        folder.chmod(stat.S_IMODE(folder.stat().st_mode) | stat.S_IRWXU)
    except OSError:
        pass


def _move_what_checks_wrote(left_in: Path, into: Path) -> None:
    """Move the plain files and folders that a grading's checks left in `left_in`, the
    folder named by SIFT_GRADE_DIR, into the new folder `into`.

    A command may have changed anything about that folder. A link stays behind, at
    `left_in` or in it: sift's grade.json was written through one. So does an entry with
    the name of a file sift writes into `into` itself, and one that cannot be moved,
    since the grade matters more than a checker's log.
    """
    if not _is_real_folder(left_in):
        return
    try:
        _make_writable(left_in)
        names = os.listdir(left_in)
    except OSError:
        return
    for name in names:
        if name in _FILES_OF_A_GRADE:
            continue
        try:
            status = os.lstat(left_in / name)
            if is_folder_itself(status):
                # Moving a folder to another parent rewrites its `..`, which needs the
                # right to write it: `chmod 555 artifacts` ended the whole grading pass.
                _make_writable(left_in / name)
            elif not stat.S_ISREG(status.st_mode):
                continue
            (left_in / name).rename(into / name)
        except OSError:
            continue


def _restore_grades(
    saved: dict[str, object], staging_dir: Path
) -> tuple[list[str], str | None]:
    """Put the trial's grades folder back as `saved` has it where a check's command left
    it otherwise. Returns what differed and the name the command's folder is kept under.

    The folder is not repaired in place: a command can leave entries that cannot be
    listed, emptied or removed, and each of those kept a planted grade in reach. What
    the command left is renamed as a whole, to a name nothing is read from, and the
    folder is written again from `saved`. Renaming also keeps a review that someone
    saved meanwhile without taking sift's lock.

    Nothing that a command can make fail runs before the rename: three ways to raise an
    error ahead of it each left a planted grade to be read as current.
    """
    grades_root = staging_dir.parent
    artifacts_dir = staging_dir / "artifacts"
    # Without the right to write these, sift cannot save the grade, nor a later check
    # its log. Only as far as the folders are real: past a link, they are not the trial's.
    for folder in (grades_root, staging_dir, artifacts_dir):
        if not _is_real_folder(folder):
            break
        _make_writable(folder)
    found = (
        _read_grades_tree(grades_root, staging_dir.name, saved)
        if _is_real_folder(grades_root)
        else {"": _NOT_AS_SAVED}
    )
    if found == saved:
        # This grading's own folder is left out of what is compared, and the next check
        # saves its log there: a link or a file the command left in its place would cost
        # every later check its log.
        # An error here would replace the check's answer with an error, and a process the
        # command left running can cause one: a failed check would leave the pass rate.
        # The cost of going on is a later check's log. `artifacts` is not made once the
        # folder above it could not be: that would make it wherever a link leads.
        try:
            for folder in (staging_dir, artifacts_dir):
                if not _is_real_folder(folder):
                    remove_whatever_is_at(folder)
                    folder.mkdir()
        except OSError:
            pass
        return [], None
    # The command's folder goes first. Whatever fails or is stopped after this, a full
    # disk included, no planted grade is where a grade is read, and what was there is
    # in the kept folder.
    kept_as = set_aside(grades_root) if os.path.lexists(grades_root) else None

    # Sorted by path parts, a folder comes right before what is in it, and only the
    # folder is named.
    changed: list[str] = []
    last_named: str | None = None
    for below in sorted(saved.keys() | found.keys(), key=lambda path: path.split("/")):
        if saved.get(below) == found.get(below):
            continue
        if last_named is not None and (last_named == "" or below.startswith(f"{last_named}/")):
            continue
        if len(changed) == _MOST_CHANGES_NAMED:
            changed.append("more under grades")
            break
        last_named = below
        changed.append(f"grades/{below}".rstrip("/"))

    grades_root.mkdir()
    for below, state in sorted(saved.items()):
        if state is _A_FOLDER:
            (grades_root / below).mkdir()
        elif isinstance(state, bytes):
            (grades_root / below).write_bytes(state)
        elif isinstance(state, str):
            (grades_root / below).symlink_to(state)
        elif isinstance(state, tuple) and found.get(below) == state and kept_as is not None:
            # Held by identity only and not changed: the file itself comes back.
            try:
                (kept_as / below).rename(grades_root / below)
                saved[below] = _file_identity(os.lstat(grades_root / below))
            except OSError:
                del saved[below]
        else:
            # A special file, an unreadable entry, or a file too large to hold that has
            # changed stays with what is set aside: sift cannot write any of them again.
            del saved[below]
    staging_dir.mkdir()
    if kept_as is not None and _is_real_folder(kept_as):
        _move_what_checks_wrote(kept_as / staging_dir.name, staging_dir)
    if not _is_real_folder(artifacts_dir):
        remove_whatever_is_at(artifacts_dir)
        artifacts_dir.mkdir()
    return changed, kept_as.name if kept_as else None


_DETAILS_THAT_NAME_A_LOG = ("log", "artifact")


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


def combine_results(
    run: RunRecord, grader: GraderSpec, results: list[CheckResult]
) -> tuple[str, list[str], dict[str, Any] | None]:
    """The verdict, the checks that ended in an error, and the graded verdict."""
    verdict, checker_errors = _combine_grade_verdict(run.status, results)
    graded = graded_verdict(
        run.status,
        results,
        exit_code=run.exit_code,
        timed_out=run.timed_out,
        outcome_of=grader.outcome_of(),
        outcomes=grader.declared_outcomes(),
    )
    return verdict, checker_errors, graded


def skipped_judge_result(check: CheckSpec) -> CheckResult:
    return CheckResult(
        name=check.name,
        type=check.type,
        layer=check.layer,
        verdict="skipped",
        notes="judge call skipped after required check failure; --all-checks runs it",
    )


def _unstage_artifact_paths(
    results: list[CheckResult], staging_dir: Path, grade_dir: Path
) -> None:
    staging_prefix = str(staging_dir)
    final_prefix = str(grade_dir)
    for res in results:
        for key in _DETAILS_THAT_NAME_A_LOG:
            val = res.details.get(key)
            if isinstance(val, str) and (
                val == staging_prefix or val.startswith(staging_prefix + os.sep)
            ):
                res.details[key] = final_prefix + val[len(staging_prefix) :]


def _swap_staged_grade_dir(grades_root: Path, grader_name: str, staging_dir: Path, grade_dir: Path) -> None:
    def rename(source: Path, target: Path) -> None:
        # Windows does not rename a folder while another process reads a file in it.
        retry_while_in_use(lambda: os.rename(source, target))

    if grade_dir.exists():
        old_dir = grades_root / f".{grader_name}.old-{secrets.token_hex(4)}"
        rename(grade_dir, old_dir)
        try:
            rename(staging_dir, grade_dir)
        except Exception:
            try:
                rename(old_dir, grade_dir)
            except OSError:
                pass
            raise
        remove_folder(old_dir, ignore_errors=True)
    else:
        rename(staging_dir, grade_dir)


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
    stale_only: bool = False,
    all_checks: bool = False,
    suite_dir: Path | None = None,
    copied_from: Path | None = None,
    lost_sandbox: str | None = None,
    grade_dir: Path | None = None,
    judge_skip_note: str | None = None,
    grade_extras: Mapping[str, Any] | None = None,
) -> tuple[GradeRecord, str]:
    """Grade one trial and write grade.json, with `grade_extras` as further keys of it.

    With `grade_dir`, below the trial's grades folder, the grade goes there and the current
    one stays. With `judge_skip_note` no judge is asked, and its result says so.

    With `lost_sandbox`, a check whose command belongs in the sandbox does not run and ends
    as an error with that text.

    Once a required check fails, the verdict is settled, but the remaining checks still run
    so that every trial has an answer from every check. Their results are marked
    ``counted=False``. Judge checks are the exception: they cost a model call, so after a
    required failure they are skipped unless ``all_checks`` is set.

    With ``regrade`` a saved grade is replaced. ``stale_only`` then keeps one that is
    current, which is read under the lock: two regrades at once grade no trial twice.
    """
    grader_hash, hash_inputs = compute_grader_hash(grader, task=task)
    # Held to read a saved grade too. While another grader's command runs, the file can
    # be one that command planted, and its grading removes it before it lets the lock go.
    with trial_grades_lock(run_dir):
        existing = read_grade(run_dir, grader.name) if stale_only or not regrade else None
        if existing is not None:
            is_current = existing.grader_hash == grader_hash
            if is_current or not regrade:
                return existing, "current" if is_current else "stale"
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
            suite_dir=suite_dir,
            copied_from=copied_from,
            lost_sandbox=lost_sandbox,
            grade_dir=grade_dir,
            judge_skip_note=judge_skip_note,
            grade_extras=grade_extras,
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
    suite_dir: Path | None,
    copied_from: Path | None,
    lost_sandbox: str | None,
    grade_dir: Path | None,
    judge_skip_note: str | None,
    grade_extras: Mapping[str, Any] | None,
) -> tuple[GradeRecord, str]:
    needs_the_lost_sandbox = _checks_for_the_sandbox(grader) if lost_sandbox else []
    grades_root = run_dir / "grades"
    grades_root.mkdir(parents=True, exist_ok=True)
    grade_dir = grade_dir or grades_root / grader.name
    staging_dir = grades_root / f".{grader.name}.staging-{secrets.token_hex(4)}"
    # Its own random name: one made from the staging folder's would be known to a command.
    final_dir = grades_root / f".{grader.name}.final-{secrets.token_hex(4)}"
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
                    record(chk, skipped_judge_result(chk))
                    continue
                if judge_skip_note and chk.type in _JUDGE_CHECK_TYPES:
                    record(chk, replace(skipped_judge_result(chk), notes=judge_skip_note))
                    # No answer, so the verdict is of the other checks.
                    results[-1].counted = False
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
                            try:
                                materialized_ws = materialize_for_grading(
                                    str(src),
                                    str(base_sha),
                                    ignore_globs_of(run.config_snapshot),
                                    run_dir / "diff.patch",
                                    overlay_dir=task.overlay,
                                )
                            except MaterializeError as exc:
                                materialize_err = str(exc)
                    if materialize_err is not None:
                        record(chk, error_result(chk, materialize_err))
                        continue
                    ws_for_check = materialized_ws

                if lost_sandbox and chk.name in needs_the_lost_sandbox:
                    record(chk, error_result(chk, lost_sandbox))
                    continue

                ctx = CheckContext(
                    run_dir=run_dir,
                    run=run,
                    task=task,
                    grade_artifacts_dir=artifacts_dir,
                    workspace=ws_for_check,
                    sandbox=sandbox,
                    passthrough_env=passthrough_env,
                    config_env=config_env,
                    suite_dir=suite_dir,
                    copied_from=copied_from,
                )
                changed: list[str] = []
                grades_kept_as: str | None = None
                restore_error: OSError | None = None
                try:
                    if chk.type == "exec":
                        res = _run_exec_check(chk, ctx)
                    else:
                        res = run_builtin_check(chk, ctx)
                finally:
                    # Before the next check reads the record, and so a later regrade
                    # does too. Also when the person stops the grading during a check.
                    # Each in its own try: one that fails must not leave the other undone.
                    if saved_grades is not None:
                        # A command that made the trial folder read-only kept sift
                        # from renaming or replacing anything in it.
                        _make_writable(run_dir)
                        try:
                            changed, grades_kept_as = _restore_grades(saved_grades, staging_dir)
                        except OSError as exc:
                            restore_error = exc
                    try:
                        changed = _restore_trial_record(run_dir, trial_record) + changed
                    except OSError as exc:
                        restore_error = restore_error or exc
                if restore_error is not None:
                    res = error_result(
                        chk,
                        "this check's command left the trial folder in a state sift could "
                        f"not put back: {restore_error}",
                    )
                if ctx.unsaved_logs:
                    # The result must not name a log that is not there.
                    res.details = {
                        key: value
                        for key, value in res.details.items()
                        if key not in _DETAILS_THAT_NAME_A_LOG
                    }
                    not_saved_note = (
                        "this check's log was not saved: sift could not write "
                        f"{', '.join(ctx.unsaved_logs)} in the grading's artifacts folder"
                    )
                    res.notes = "; ".join(note for note in (res.notes, not_saved_note) if note)
                if changed:
                    res.details = {**res.details, "trial_record_restored": changed}
                    restored_note = (
                        f"this check's command changed {', '.join(changed)} in the trial "
                        "folder, and sift put back what was there before the check"
                    )
                    if grades_kept_as:
                        restored_note += f"; the grades folder it left is kept as {grades_kept_as}"
                    res.notes = "; ".join(note for note in (res.notes, restored_note) if note)
                record(chk, res)
        finally:
            if materialized_ws is not None:
                remove_folder(materialized_ws, ignore_errors=True)

        _unstage_artifact_paths(results, staging_dir, grade_dir)
        verdict, checker_errors, graded = combine_results(run, grader, results)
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
            graded_verdict=graded,
        )
        # Not into the staging folder, whose path the commands were given: one swapped it
        # for a link to the reviews folder, and sift's grade.json was read there as the
        # review of a person named "grade".
        final_dir.mkdir()
        _move_what_checks_wrote(staging_dir, final_dir)
        grade_path = write_grade_to_dir(final_dir, grader, grade)
        if grade_extras:
            atomic_write_json(grade_path, {**grade.to_dict(), **grade_extras})
        grade_dir.parent.mkdir(parents=True, exist_ok=True)
        _swap_staged_grade_dir(grades_root, grade_dir.name, final_dir, grade_dir)
        return grade, "graded"
    finally:
        for leftover in (staging_dir, final_dir):
            try:
                remove_whatever_is_at(leftover)
            except (OSError, RecursionError):
                # RecursionError: Python 3.11 removes a folder tree by recursion, and
                # a command can leave one 3,000 folders deep.
                pass


def grade_trial(
    suite: SuiteSpec,
    grader: GraderSpec,
    run_dir: Path,
    run: RunRecord,
    *,
    regrade: bool = False,
    stale_only: bool = False,
    all_checks: bool = False,
    copied_from: Path | None = None,
    task: TaskSpec | None = None,
    grade_dir: Path | None = None,
    judge_skip_note: str | None = None,
    grade_extras: Mapping[str, Any] | None = None,
) -> tuple[GradeRecord, str]:
    """Grade one trial with what its eval says now about its task and config.

    `copied_from` is where the trial is kept, when `run_dir` is a copy of it. A `task` given
    is graded with in place of today's.
    """
    cfg = suite.configs.get(run.config)
    return grade_run(
        run_dir,
        run,
        task
        or suite.tasks.get(run.task)
        or TaskSpec.from_snapshot(run.task, run.task_snapshot),
        grader,
        sandbox=cfg.sandbox if cfg is not None else None,
        passthrough_env=cfg.passthrough_env if cfg is not None else (),
        config_env=cfg.env if cfg is not None else None,
        regrade=regrade,
        stale_only=stale_only,
        all_checks=all_checks,
        suite_dir=suite.root_dir,
        copied_from=copied_from,
        lost_sandbox=_lost_sandbox(suite, run),
        grade_dir=grade_dir,
        judge_skip_note=judge_skip_note,
        grade_extras=grade_extras,
    )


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
        raise UnknownNameError(f"Unknown grader {gname!r} in suite {suite.name!r}")
    grader = suite.graders[gname]

    runs, _ = discover_runs(suite.runs_dir, suite.name, tasks=tasks, configs=configs)
    to_grade: list[tuple[Path, RunRecord]] = []
    skipped_infra = 0
    for rdir, run in runs:
        if run.status == "infra_error":
            skipped_infra += 1
            continue
        to_grade.append((rdir, run))

    graded_now: list[RunRecord] = []

    def _one(item: tuple[Path, RunRecord]) -> tuple[Path, GradeRecord, str]:
        rdir, run = item
        grade, action = grade_trial(
            suite, grader, rdir, run, regrade=regrade, all_checks=all_checks
        )
        if action == "graded":
            graded_now.append(run)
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
        with worker_pool(jobs) as pool:
            futs = [pool.submit(_one, item) for item in to_grade]
            for fut in as_they_end(futs):
                rdir, grade, action = fut.result()
                out_results.append((rdir, grade))
                if action == "graded":
                    graded += 1
                elif action == "current":
                    skipped_current += 1
                elif action == "stale":
                    stale_detected += 1

    configs_graded = sorted({run.config for _, run in to_grade} & suite.configs.keys())
    warning = checks_outside_sandbox_warning(
        grader, [suite.configs[name] for name in configs_graded]
    )
    return GradeSummary(
        graded=graded,
        skipped_current=skipped_current,
        stale_detected=stale_detected,
        skipped_infra=skipped_infra,
        results=out_results,
        warnings=[
            *([warning] if warning else []),
            *_removed_config_warnings(suite, grader, graded_now),
        ],
    )
