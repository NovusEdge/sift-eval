"""Do the agent's own tests cover its change?"""

from __future__ import annotations

import os
import subprocess
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path

from sift_eval.checkers import (
    CheckContext,
    diff_truncated_result,
    error_result,
    matches_any_glob,
)
from sift_eval.checkers.test_truth import SuiteRun, run_tests
from sift_eval.cross_os import remove_folder
from sift_eval.models import CheckResult, CheckSpec
from sift_eval.workspace import (
    MaterializeError,
    ignore_globs_of,
    materialize_for_grading,
)


def check_own_tests(check: CheckSpec, ctx: CheckContext) -> CheckResult:
    test_paths = check.config.get("test_paths")
    if not isinstance(test_paths, list) or not test_paths:
        return error_result(check, "own_tests requires 'test_paths' as a list of globs")
    patterns = [str(p) for p in test_paths]
    if all(p in ctx.task.immutable_paths for p in patterns):
        return _answer(check, "pass", "not asked for tests: the task forbids changing them")

    ws_meta = ctx.run.workspace or {}
    if ws_meta.get("diff_truncated"):
        return diff_truncated_result(check)
    changed = ws_meta.get("changed_files") or {}
    written = [*changed.get("added", []), *changed.get("modified", [])]
    own_test_files = [path for path in written if matches_any_glob(path, patterns)]
    if not own_test_files:
        return _answer(
            check,
            "fail",
            f"the agent added or modified no file matching test_paths: {', '.join(patterns)}",
        )
    # Also the test files it deleted: one left in place could fail for its own reasons.
    own_test_files += [p for p in changed.get("deleted", []) if matches_any_glob(p, patterns)]

    try:
        return _run_before_and_after(check, ctx, patterns, own_test_files)
    except (MaterializeError, OSError, subprocess.SubprocessError) as exc:
        return error_result(check, f"could not rebuild the agent's files: {exc}")


def _run_before_and_after(
    check: CheckSpec, ctx: CheckContext, patterns: list[str], own_test_files: list[str]
) -> CheckResult:
    # The order spares runs: tests that pass without the change settle it with one.
    with _rebuilt(ctx, only_paths=own_test_files) as before:
        without_change = run_tests(check, before, log_name=f"{check.name}.without-change.log")
    if isinstance(without_change, CheckResult):
        return without_change
    if without_change.exit_code == 0 and not without_change.timed_out:
        notes = "the agent's tests also pass without the change, so none of them covers it"
        return _answer(check, "fail", notes, without_change)

    with _rebuilt(ctx) as after:
        with_change = run_tests(check, after, log_name=f"{check.name}.log")
    if isinstance(with_change, CheckResult):
        return with_change
    if not _all_passed(with_change):
        notes = f"the agent's tests do not pass on the agent's final code: {_summary(with_change)}"
        return _answer(check, "fail", notes, with_change)

    with _rebuilt(ctx, with_change=False) as start:
        assert start.workspace is not None
        # A test command can fail for want of any test, which says nothing about the change.
        original = (
            run_tests(check, start, log_name=f"{check.name}.original.log")
            if _holds_a_match(start.workspace, patterns)
            else None
        )
    if isinstance(original, CheckResult):
        return original
    if original is not None and (original.exit_code != 0 or original.timed_out):
        return error_result(
            check,
            "the tests failed before the agent started, so their failing without the change "
            "does not show that they cover it",
            details={"log": str(original.log_path)},
        )
    notes = f"the agent's tests fail without the change and pass with it: {_summary(with_change)}"
    return _answer(check, "pass", notes, with_change)


@contextmanager
def _rebuilt(
    ctx: CheckContext, *, with_change: bool = True, only_paths: Sequence[str] | None = None
) -> Iterator[CheckContext]:
    """A context whose workspace is a copy without the overlay, removed after the ``with``."""
    ws_meta = ctx.run.workspace or {}
    source, tree_sha = ws_meta.get("source"), ws_meta.get("baseline_tree_sha")
    if not source or not tree_sha:
        raise MaterializeError("Run has no recorded workspace/baseline_tree_sha")
    folder = materialize_for_grading(
        str(source),
        str(tree_sha),
        ignore_globs_of(ctx.run.config_snapshot),
        ctx.run_dir / "diff.patch" if with_change else None,
        only_paths=only_paths,
    )
    try:
        yield replace(ctx, workspace=folder)
    finally:
        # The tests can leave folders too deep to walk (a RecursionError up to Python 3.11).
        # An error here would end the grading of every trial after this one.
        try:
            remove_folder(folder, ignore_errors=True)
        except (OSError, RecursionError):
            pass


def _holds_a_match(folder: Path, patterns: list[str]) -> bool:
    for here, subfolders, names in os.walk(folder):
        subfolders[:] = [name for name in subfolders if name != ".git"]
        relative = Path(here).relative_to(folder)
        if any(matches_any_glob((relative / name).as_posix(), patterns) for name in names):
            return True
    return False


def _all_passed(run: SuiteRun) -> bool:
    counts = run.counts
    return (
        run.exit_code == 0
        and not run.timed_out
        and counts is not None
        and counts["passed"] > 0
        and counts["failed"] == 0
    )


def _summary(run: SuiteRun) -> str:
    if run.timed_out:
        return "the test command timed out"
    if run.counts is None:
        return f"exit_code={run.exit_code}, no summary line in the output"
    counts = run.counts
    return f"{counts['passed']} passed, {counts['failed']} failed, exit_code={run.exit_code}"


def _answer(
    check: CheckSpec, verdict: str, notes: str, run: SuiteRun | None = None
) -> CheckResult:
    return CheckResult(
        name=check.name,
        type=check.type,
        layer=check.layer,
        verdict=verdict,
        score=1.0 if verdict == "pass" else 0.0,
        notes=notes,
        details={"log": str(run.log_path)} if run is not None else {},
    )
