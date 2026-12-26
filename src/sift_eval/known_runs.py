"""Known runs: saved trials whose right answer is known, kept with the eval in
`known/<task>/<name>/`, so that a change to a grader can be tested on them."""

from __future__ import annotations

import json
import re
import shutil
import tempfile
import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from sift_eval.eval_hashes import known_run_hash
from sift_eval.grader import _JUDGE_CHECK_TYPES, grade_trial
from sift_eval.models import (
    GradeRecord,
    GraderSpec,
    RunRecord,
    SuiteSpec,
    TaskSpec,
    UnknownNameError,
)
from sift_eval.runner import run_suite
from sift_eval.store import (
    KNOWN_DIR,
    KNOWN_FILE,
    _load_toml,
    _validate_name,
    atomic_write_text,
    load_json,
    remove_whatever_is_at,
    trial_grades_lock,
)
from sift_eval.trajectory_file import TRAJECTORY_FILE
from sift_eval.workspace import _git

KNOWN_KEYS = frozenset(
    {"why", "verdict", "grader", "suggested", "trial_folder", "checks"}
)
ANSWERS = ("pass", "fail")
_SUGGESTED_NOTE = "# Counts once a person removes this line."
# The agent program's raw output, which no check reads and which is most of a trial's size,
# and what belongs to earlier gradings.
_NOT_COPIED = frozenset({"grades", ".grades.lock", "stdout.txt", "stderr.txt", TRAJECTORY_FILE})
# What an agent did, which a run made from a patch does not have. The guards answer
# `uncertain` on it, and then no such run could ever be graded a pass.
_CHECKS_OF_STEPS = frozenset({"trajectory", "overlay_guard", "eval_guard"})


@dataclass(frozen=True)
class KnownRun:
    task: str
    name: str
    folder: Path
    why: str
    verdict: str | None = None
    """What the whole trial has to be graded."""
    checks: Mapping[str, str] = field(default_factory=dict)
    """What single checks have to answer, by name."""
    grader: str | None = None
    """The one grader this says something about, or None for any."""
    suggested: bool = False
    """No person has confirmed it yet, so it is graded and shown but fails nothing."""
    trial_folder: str | None = None
    """Where the trial lay when it was copied, from the eval folder if it was inside. None for
    a run made from a patch, in which no agent took a step."""


def _checked_answer(value: Any, what: str) -> str:
    if value not in ANSWERS:
        raise ValueError(f"{what} must be 'pass' or 'fail', not {value!r}")
    return str(value)


def _checked_expectation(verdict: Any, checks: Any) -> tuple[str | None, dict[str, str]]:
    if not isinstance(checks, Mapping):
        raise ValueError("'checks' must be a table")
    if verdict is None and not checks:
        raise ValueError("a known run needs a 'verdict', or a check's answer under [checks]")
    return (
        None if verdict is None else _checked_answer(verdict, "'verdict'"),
        {str(name): _checked_answer(answer, f"check {name!r}") for name, answer in checks.items()},
    )


def parse_known_run(raw: dict[str, Any], path: Path) -> KnownRun:
    """`path` is that of the run's known.toml, whose folders give its task and name."""
    try:
        verdict, checks = _checked_expectation(raw.get("verdict"), raw.get("checks", {}))
        for key in ("why", "grader", "trial_folder"):
            if not isinstance(raw.get(key, ""), str):
                raise ValueError(f"'{key}' must be a string")
        suggested = raw.get("suggested", False)
        if not isinstance(suggested, bool):
            raise ValueError("'suggested' must be true or false")
        why = raw.get("why", "").strip()
        if not why:
            raise ValueError("'why' must say how the answer is known")
    except ValueError as exc:
        raise ValueError(f"{path}: {exc}") from exc
    return KnownRun(
        task=path.parent.parent.name,
        name=path.parent.name,
        folder=path.parent,
        why=why,
        verdict=verdict,
        checks=checks,
        grader=raw.get("grader"),
        suggested=suggested,
        trial_folder=raw.get("trial_folder"),
    )


def known_run_files(suite_root: Path) -> list[Path]:
    return sorted((suite_root / KNOWN_DIR).glob(f"*/*/{KNOWN_FILE}"))


def load_known_runs(suite: SuiteSpec) -> list[KnownRun]:
    return [parse_known_run(_load_toml(path), path) for path in known_run_files(suite.root_dir)]


class KnownRunNotFoundError(LookupError):
    pass


class KnownRunChangedError(Exception):
    """It is not what the person read."""


def find_known_run(suite: SuiteSpec, task: str, name: str) -> KnownRun:
    """Both names can come from a request, so they are looked up and make no path."""
    for path in known_run_files(suite.root_dir):
        if (path.parent.parent.name, path.parent.name) == (task, name):
            return parse_known_run(_load_toml(path), path)
    raise KnownRunNotFoundError(f"The eval has no known run {task}/{name}")


def confirm_known_run(suite: SuiteSpec, task: str, name: str, *, digest: str) -> KnownRun:
    """Make a suggested run count. `digest` is the known_run_hash of what the person read."""
    known = find_known_run(suite, task, name)
    if known_run_hash(known.folder) != digest:
        raise KnownRunChangedError(f"{task}/{name} changed after it was read. Read it again")
    if not known.suggested:
        return known
    path = known.folder / KNOWN_FILE
    kept = [
        line
        for line in path.read_text(encoding="utf-8").splitlines(keepends=True)
        if line.strip() != _SUGGESTED_NOTE and not re.match(r"\s*suggested\s*=", line)
    ]
    text = "".join(kept)
    try:
        confirmed = parse_known_run(tomllib.loads(text), path)
    except ValueError:
        confirmed = None
    # The line can also stand inside a string that covers several.
    if confirmed != replace(known, suggested=False):
        raise ValueError(f"Remove 'suggested = true' from {path} by hand; sift cannot tell it apart")
    atomic_write_text(path, text)
    return confirmed


def toml_string(text: str) -> str:
    # A JSON string is a TOML string, except that TOML wants DEL escaped too.
    return json.dumps(text, ensure_ascii=False).replace("\x7f", "\\u007f")


def _known_toml(
    *,
    why: str,
    verdict: str | None,
    checks: Mapping[str, str],
    grader: str | None,
    suggested: bool,
    trial_folder: str | None,
) -> str:
    lines = [f"why = {toml_string(why)}"]
    if verdict is not None:
        lines.append(f"verdict = {toml_string(verdict)}")
    if grader is not None:
        lines.append(f"grader = {toml_string(grader)}")
    if suggested:
        lines += [_SUGGESTED_NOTE, "suggested = true"]
    if trial_folder is not None:
        lines += [
            "# Where the trial lay. overlay_guard and eval_guard compare it with the trace.",
            f"trial_folder = {toml_string(trial_folder)}",
        ]
    if checks:
        lines += ["", "[checks]"]
        lines += [f"{toml_string(name)} = {toml_string(checks[name])}" for name in checks]
    return "\n".join(lines) + "\n"


def _left_out(names: Sequence[str]) -> set[str]:
    # `sift reparse` keeps each trace it replaced under the name trace.jsonl.before-reparse.
    return {
        name for name in names if name in _NOT_COPIED or name.startswith("trace.jsonl.before-reparse")
    }


def _require_usable(suite: SuiteSpec, run: RunRecord) -> None:
    if run.task not in suite.tasks:
        raise UnknownNameError(f"Unknown task {run.task!r} in suite {suite.name!r}")
    if run.status == "infra_error":
        raise ValueError("the trial ended in an infra error, so it holds no work to grade")
    if (run.workspace or {}).get("diff_truncated"):
        # Every check that needs the workspace fails it, whatever the check is worth.
        raise ValueError("the trial's diff was cut off, so its grade says nothing about a check")


def add_known_run(
    suite: SuiteSpec,
    name: str,
    trial_dir: Path,
    *,
    why: str,
    verdict: str | None = None,
    checks: Mapping[str, str] | None = None,
    grader: str | None = None,
    suggested: bool = False,
    made_from_a_patch: bool = False,
) -> Path:
    """Copy a saved trial into the eval's known runs, and return its folder there."""
    _validate_name(name, "known run")
    verdict, checks = _checked_expectation(verdict, checks or {})
    why = why.strip()
    if not why:
        raise ValueError("say why the answer is known")
    if grader is not None and grader not in suite.graders:
        raise UnknownNameError(f"Unknown grader {grader!r} in suite {suite.name!r}")
    seen_by = suite.graders.get(grader or suite.default_grader)
    known_checks = {
        check.name
        for check in (seen_by.checks if seen_by else ())
        if not (made_from_a_patch and check.type in _CHECKS_OF_STEPS)
    }
    for check in checks:
        if check not in known_checks:
            there = ", ".join(sorted(known_checks)) or "none"
            raise UnknownNameError(
                f"The grader has no check {check!r} that can answer on this run. "
                f"These can: {there}"
            )

    trial_dir = trial_dir.resolve()
    if not (trial_dir / "run.json").is_file():
        raise FileNotFoundError(f"No run.json in {trial_dir}")
    trial_folder = None
    if not made_from_a_patch:
        inside = trial_dir.is_relative_to(suite.root_dir)
        trial_folder = (
            trial_dir.relative_to(suite.root_dir) if inside else trial_dir
        ).as_posix()

    # While a grading runs, a check's command can have changed the trial's own files.
    with trial_grades_lock(trial_dir):
        run = RunRecord.from_dict(load_json(trial_dir / "run.json"))
        _require_usable(suite, run)
        folder = suite.root_dir / KNOWN_DIR / _validate_name(run.task, "task") / name
        if folder.exists():
            raise FileExistsError(f"{folder} exists. Give this run another name")
        try:
            shutil.copytree(
                trial_dir,
                folder,
                symlinks=True,
                ignore=lambda at, names: _left_out(names) if Path(at) == trial_dir else set(),
            )
            text = _known_toml(
                why=why,
                verdict=verdict,
                checks=checks,
                grader=grader,
                suggested=suggested,
                trial_folder=trial_folder,
            )
            atomic_write_text(folder / KNOWN_FILE, text)
            attributes = suite.root_dir / KNOWN_DIR / ".gitattributes"
            if not attributes.exists():
                # Git on Windows checks text out with CRLF, and `git apply` then refuses
                # a diff.patch.
                atomic_write_text(attributes, "* -text\n")
        except BaseException:
            remove_whatever_is_at(folder)
            raise
    return folder


def add_known_patch(
    suite: SuiteSpec,
    name: str,
    task: str,
    patch: Path,
    *,
    config: str | None = None,
    **expectation: Any,
) -> Path:
    """Make a trial out of a patch to the task's workspace, and keep it as a known run.

    It has no steps, so it is graded without the checks that read only those.
    """
    if task not in suite.tasks:
        raise UnknownNameError(f"Unknown task {task!r} in suite {suite.name!r}")
    if suite.tasks[task].workspace is None:
        raise ValueError(f"task {task!r} has no workspace to apply a patch to")
    config = config or suite.default_config
    if config not in suite.configs:
        raise UnknownNameError(f"Unknown config {config!r} in suite {suite.name!r}")
    with tempfile.TemporaryDirectory(prefix="sift-known-", ignore_cleanup_errors=True) as runs_dir:
        trial_dir = run_patch(
            suite.root_dir, task, patch.read_bytes(), config=config, runs_dir=runs_dir
        )[0]
        return add_known_run(suite, name, trial_dir, made_from_a_patch=True, **expectation)


def run_patch(
    suite_root: Path,
    task: str,
    patch: bytes,
    *,
    config: str,
    runs_dir: str,
    add_task: TaskSpec | None = None,
) -> tuple[Path, RunRecord]:
    """A trial whose only work is the patch. `add_task` is as in `run_suite`."""

    def apply_patch(_task: dict[str, Any], ctx: Any) -> str:
        applied = _git(
            ["apply", "--whitespace=nowarn", "-"],
            cwd=ctx.workspace,
            check=False,
            input_bytes=patch,
        )
        if applied.returncode != 0:
            raise ValueError(applied.stderr.decode("utf-8", "replace").strip())
        return ""

    summary = run_suite(
        suite_root,
        config=config,
        tasks=[task],
        n=1,
        runs_dir=runs_dir,
        target=apply_patch,
        add_task=add_task,
    )
    trial_dir, run = summary.runs[0]
    if run.status != "ok":
        raise ValueError(f"the patch could not be applied to {task!r}: {run.error}")
    left_out = (run.workspace or {}).get("ignored_paths")
    if left_out:
        raise ValueError(
            "the patch writes files that a .gitignore leaves out of the diff: "
            f"{', '.join(left_out)}"
        )
    return trial_dir, run


def without_checks_of_steps(known: KnownRun, grader: GraderSpec) -> GraderSpec:
    """The grader as it grades this run: one made from a patch has no steps to read."""
    return grader if known.trial_folder is not None else without_step_checks(grader)


def without_step_checks(grader: GraderSpec) -> GraderSpec:
    """The grader without the checks that read an agent's steps, for a run that has none."""
    answering = [check for check in grader.checks if check.type not in _CHECKS_OF_STEPS]
    return replace(grader, checks=tuple(answering))


def grade_a_copy(
    suite: SuiteSpec,
    grader: GraderSpec,
    known: KnownRun,
    config: str | None = None,
    *,
    task: TaskSpec | None = None,
    judge_skip_note: str | None = None,
) -> GradeRecord:
    """Commands run in the sandbox of `config`, or in that of the config the run was made
    under while the eval still has it. `task` and `judge_skip_note` are as in `grade_trial`."""
    with tempfile.TemporaryDirectory(prefix="sift-known-", ignore_cleanup_errors=True) as folder:
        copy = Path(folder) / known.name
        shutil.copytree(known.folder, copy, symlinks=True)
        # The copy of a read-only folder is read-only, and the grade is written in it.
        copy.chmod(0o700)
        run = RunRecord.from_dict(load_json(copy / "run.json"))
        if run.task != known.task:
            raise ValueError(f"run.json is of task {run.task!r}")
        workspace = (task or suite.tasks[known.task]).workspace
        if run.workspace and workspace is not None:
            # run.json has the fixture's path on the machine the trial ran on. Its tree hash
            # still says whether this is the same fixture.
            run.workspace = {**run.workspace, "source": str(workspace)}
        if config is not None:
            run.config = config
        elif run.config not in suite.configs:
            run.config = suite.default_config
        grader = without_checks_of_steps(known, grader)
        judges ={check.name for check in grader.checks if check.type in _JUDGE_CHECK_TYPES}
        grade, _ = grade_trial(
            suite,
            grader,
            copy,
            run,
            # A judge is skipped after a required failure, unless its answer is what is asked.
            all_checks=not judges.isdisjoint(known.checks),
            copied_from=suite.root_dir / known.trial_folder if known.trial_folder else None,
            task=task,
            judge_skip_note=judge_skip_note,
        )
    return grade


def wrong_answers(known: KnownRun, grade: GradeRecord) -> dict[str | None, str]:
    """A line for each wrong answer, by the check's name, and by None for the verdict."""
    wrong: dict[str | None, str] = {}
    if known.verdict is not None and grade.verdict != known.verdict:
        wrong[None] = f"graded {grade.verdict}, and {known.verdict} is right"
    answers = {check.name: check.verdict for check in grade.checks}
    for name, right in known.checks.items():
        if name not in answers:
            wrong[name] = f"the grader has no check {name!r}, which has to answer {right}"
        elif answers[name] != right:
            wrong[name] = f"check {name!r} answers {answers[name]}, and {right} is right"
    return wrong


def grade_known_runs(
    suite: SuiteSpec, *, config: str, grader: str, tasks: Sequence[str] | None = None
) -> list[dict[str, Any]]:
    """Grade each known run that says something about `grader`, in the sandbox of `config`."""
    rows = []
    for known in load_known_runs(suite):
        if known.grader not in (None, grader) or (tasks and known.task not in tasks):
            continue
        row: dict[str, Any] = {
            "task": known.task,
            "name": known.name,
            "why": known.why,
            "suggested": known.suggested,
            "expected": {"verdict": known.verdict, "checks": dict(known.checks)},
            "verdict": None,
            "checks": {},
        }
        rows.append(row)
        if known.task not in suite.tasks:
            row["wrong"] = [f"the eval has no task {known.task!r}"]
            continue
        try:
            grade = grade_a_copy(suite, suite.graders[grader], known, config)
        except (OSError, ValueError, KeyError) as exc:
            # One damaged folder must not hide the answers on the others.
            row["wrong"] = [f"could not be graded: {type(exc).__name__}: {exc}"]
            continue
        row["verdict"] = grade.verdict
        row["checks"] = {check.name: check.verdict for check in grade.checks}
        row["wrong"] = list(wrong_answers(known, grade).values())
    return rows
