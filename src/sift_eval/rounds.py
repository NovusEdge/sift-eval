"""Grading saved trials under the stored versions of a grader, beside their current grades.

A round is what the grader was after one change: for each task, the version in force then.
Its grade of a trial is in `grades/.rounds/<grader>/<version>/` in the trial folder. Its grade
of a known run is in `.sift/known-grades/<grader>/<version>/<known_run_hash>/` in the eval
folder, since `known/` is committed with the eval.
"""

from __future__ import annotations

import shlex
import shutil
import tempfile
import tomllib
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from itertools import groupby
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict

from sift_eval.checkers.decision_model import missing_variables
from sift_eval.cross_os import remove_folder
from sift_eval.eval_hashes import known_run_hash
from sift_eval.grader import _JUDGE_CHECK_TYPES, grade_trial
from sift_eval.known_runs import (
    KnownRun,
    grade_a_copy,
    known_run_files,
    parse_known_run,
    wrong_answers,
)
from sift_eval.models import (
    GradeRecord,
    GraderSpec,
    RunRecord,
    SuiteSpec,
    TaskSpec,
    UnknownNameError,
)
from sift_eval.regrading import JudgeCheck, _judge
from sift_eval.store import (
    _exec_command,
    _load_toml,
    _parse_grader,
    atomic_write_json,
    compute_grader_hash,
    discover_runs,
    load_json,
    read_grade,
    trial_grades_lock,
)
from sift_eval.versions import read_log, store_versions, versions_dir

# What the card shows without being asked for older ones.
SHOWN_ROUNDS = 5
# The notes of a judge check that waits for the person.
NOT_ASKED = "judge not asked: `sift rounds --judge` asks it"


class RoundTrial(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task: str
    config_slug: str
    trial_id: str
    verdict: str | None
    """Null until the trial is graded under this round's version."""


class RoundKnownRun(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task: str
    name: str
    expected_verdict: str | None
    expected_checks: dict[str, str]
    verdict: str | None
    """Null until the run is graded under this round's version."""
    wrong: list[str] | None
    """Empty when the version gives the known answers. Null while that is not known: not
    graded, or an answer still depends on a judge that was not asked."""


class Round(BaseModel):
    model_config = ConfigDict(extra="forbid")

    number: int
    """From 0, the oldest, and kept for good. What grades this round alone."""
    made_at: str
    why: str
    proposal_id: str | None
    """The accepted proposal that made the change; null for one made by hand."""
    rebuilt: bool
    approximate: bool
    approximate_why: list[str]
    judge_checks_not_run: list[str]
    """Judge checks without an answer in a trial's grade of this round."""
    judges: list[JudgeCheck]
    """What each of those checks asks, under this round's grader."""
    judge_calls: int
    """The calls that asking them would take, for trials and known runs."""
    trials: list[RoundTrial]
    known_runs: list[RoundKnownRun]


class RoundList(BaseModel):
    model_config = ConfigDict(extra="forbid")

    grader: str
    batch_id: str | None
    rounds: list[Round]
    """Newest first."""
    running: bool = False
    error: str | None = None
    """What ended the last grading that the server started."""


class RoundsGraded(BaseModel):
    model_config = ConfigDict(extra="forbid")

    graded: int
    """Grades this call wrote."""
    judge_calls: int
    """The judge calls that the selected rounds still lack."""


@dataclass(frozen=True)
class _Round:
    number: int
    """From 0, the oldest. The log only grows, so a round keeps its number."""
    made_at: str
    why: str
    proposal_id: str | None
    rebuilt: bool
    versions: dict[str, dict[str, Any]]
    """By task, the manifest in force, with its version hash under "version"."""


def _grader_name(suite: SuiteSpec, grader_name: str | None) -> str:
    name = grader_name or suite.default_grader
    if name not in suite.graders:
        raise UnknownNameError(f"Unknown grader {name!r} in suite {suite.name!r}")
    return name


def _rounds(suite: SuiteSpec, grader_name: str) -> list[_Round]:
    """Oldest first. A change that only adds a task is no round of its own."""
    manifests: dict[str, dict[str, Any]] = {}
    changes = groupby(
        (entry for entry in read_log(suite) if entry["grader"] == grader_name),
        key=lambda entry: (entry["made_at"], entry["why"]),
    )
    rounds: list[_Round] = []
    in_force: dict[str, dict[str, Any]] = {}
    for (made_at, why), lines in changes:
        replaced = rebuilt = False
        proposal_id = None
        for line in lines:
            # A line from before sift kept it has none.
            proposal_id = proposal_id or line.get("proposal_id")
            version = line["version"]
            if version not in manifests:
                saved = load_json(versions_dir(suite) / f"{version}.json")
                manifests[version] = {**saved, "version": version}
            for task in line["tasks"]:
                replaced = replaced or task in in_force
                in_force[task] = manifests[version]
            rebuilt = rebuilt or line["rebuilt"]
        if replaced or not rounds:
            rounds.append(
                _Round(len(rounds), made_at, why, proposal_id, rebuilt, dict(in_force))
            )
    return rounds


def round_count(suite: SuiteSpec, grader_name: str) -> int:
    return len(_rounds(suite, grader_name))


def _batch_trials(
    suite: SuiteSpec, batch: str | None
) -> tuple[str | None, list[tuple[Path, RunRecord]]]:
    """The trials of `batch`, or of the newest one."""
    runs, _ = discover_runs(suite.runs_dir, suite.name)
    if batch is None:
        batched = [run for _, run in runs if run.batch_id]
        if batched:
            batch = max(batched, key=lambda run: (run.started_at, run.trial_id)).batch_id
    # As in `sift grade`: what stopped an infra_error trial was not the agent.
    return batch, [
        (run_dir, run)
        for run_dir, run in runs
        if run.status != "infra_error" and (batch is None or run.batch_id == batch)
    ]


def _grade_dir(run_dir: Path, grader_name: str, version: str) -> Path:
    return run_dir / "grades" / ".rounds" / grader_name / version


def _read_round_grade(grade_dir: Path) -> tuple[GradeRecord, list[str]] | None:
    """The grade, and why it may differ from what the version gave."""
    try:
        data = load_json(grade_dir / "grade.json")
    except FileNotFoundError:
        return None
    return GradeRecord.from_dict(data), data["approximate_why"]


def _blob(suite: SuiteSpec, sha: str) -> bytes:
    return (versions_dir(suite) / "blobs" / sha).read_bytes()


def _stored_grader(suite: SuiteSpec, manifest: dict[str, Any]) -> GraderSpec:
    """The version's grader, with its script paths as they were: nothing is restored."""
    current = suite.graders[manifest["grader"]]
    text = _blob(suite, manifest["grader_sha"]).decode("utf-8")
    assert current.source_path is not None
    return _parse_grader(tomllib.loads(text), current.source_path)


def _caveats(grader: GraderSpec, manifest: dict[str, Any]) -> list[str]:
    """Why a grade under this version may differ from what the version gave then."""
    caveats = []
    if manifest["rebuilt"]:
        caveats.append("rebuilt: its scripts and hidden tests are those of the day it was rebuilt")
    caveats += [
        f"check {check.name}: sift keeps a script only when it is the first word of cmd, "
        "so any other file the command reads is today's"
        for check in grader.checks
        if check.type == "exec" and check.name not in manifest["scripts"]
    ]
    return caveats


def _restored_script(suite: SuiteSpec, path: Path, content: bytes, folder: Path) -> Path:
    """Today's script when it is the stored one, so that it finds what lies beside it.
    Else the stored one in `folder`, with copies of today's files around it."""
    if path.is_file() and path.read_bytes() == content:
        return path
    # Only a folder of the eval's own: elsewhere it can be /usr/bin, and the eval's root
    # holds the trials.
    if suite.root_dir in path.parent.parents and path.parent.is_dir():
        shutil.copytree(path.parent, folder, ignore=shutil.ignore_patterns("__pycache__"))
    folder.mkdir(parents=True, exist_ok=True)
    copy = folder / path.name
    copy.write_bytes(content)
    copy.chmod(0o755)
    return copy


def _restore(
    suite: SuiteSpec, manifest: dict[str, Any], folder: Path
) -> tuple[GraderSpec, Path | None]:
    """The version's grader with its scripts, and its hidden tests, written under `folder`."""
    grader = _stored_grader(suite, manifest)
    checks = []
    for check in grader.checks:
        sha = manifest["scripts"].get(check.name)
        if sha is not None:
            script, *arguments = _exec_command(check)
            restored = _restored_script(
                suite, Path(script), _blob(suite, sha), folder / "scripts" / check.name
            )
            cmd = shlex.join([str(restored), *arguments])
            check = replace(check, config={**check.config, "cmd": cmd})
        checks.append(check)
    overlay = None
    if manifest["overlay"]:
        overlay = folder / "overlay"
        for name, sha in manifest["overlay"].items():
            target = overlay / name
            # A manifest is a file in the eval folder, which can be anybody's.
            if Path(name).anchor or ".." in Path(name).parts:
                raise ValueError(f"version {manifest['version']} names a file {name!r}")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(_blob(suite, sha))
    return replace(grader, checks=tuple(checks)), overlay


def _task_of(
    suite: SuiteSpec,
    run: RunRecord,
    grader: GraderSpec,
    manifest: dict[str, Any],
    overlay: Path | None,
) -> TaskSpec:
    """The task as the version's checks read it."""
    today = suite.tasks.get(run.task) or TaskSpec.from_snapshot(run.task, run.task_snapshot)
    stored = manifest["task"]
    # A command check's version holds the whole task except the intent, which its hash
    # does not cover.
    runs_exec = any(check.type == "exec" for check in grader.checks)
    return TaskSpec(
        name=run.task,
        prompt=stored.get("prompt", ""),
        workspace=today.workspace,
        immutable_paths=tuple(stored.get("immutable_paths", ())),
        overlay=overlay,
        tags=tuple(stored.get("tags", ())),
        expected=stored.get("expected", {}),
        extra=stored.get("extra", {}),
        intent=today.intent if runs_exec else stored.get("intent", ""),
    )


def _unanswered_judges(grade: GradeRecord) -> list[str]:
    """The judge checks to ask when the person allows it: not asked yet, or not answered.
    One skipped after a required failure is neither."""
    return [
        check.name
        for check in grade.checks
        if check.type in _JUDGE_CHECK_TYPES
        and (check.verdict == "error" or check.notes == NOT_ASKED)
    ]


def _current_grade(run_dir: Path, grader: GraderSpec, task: TaskSpec) -> GradeRecord | None:
    """The trial's current grade, when it was made with this version: its answers, of a
    judge too, need not be asked for again."""
    with trial_grades_lock(run_dir):
        grade = read_grade(run_dir, grader.name)
    if grade is None:
        return None
    made_by = grade.hash_inputs.get("sift_version")
    if not made_by:
        return None
    if compute_grader_hash(grader, task=task, version=made_by)[0] != grade.grader_hash:
        return None
    for check in grade.checks:
        # They name files of the current grade's folder, which a regrade replaces.
        check.details.pop("log", None)
        check.details.pop("artifact", None)
    return grade


@contextmanager
def _scratch(suite: SuiteSpec) -> Iterator[Path]:
    # In the eval folder, where a sandbox that reaches the eval's scripts reaches these.
    parent = suite.root_dir / ".sift"
    parent.mkdir(exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix="rounds-", dir=parent))
    try:
        yield folder
    finally:
        remove_folder(folder, ignore_errors=True)


def _known_runs(suite: SuiteSpec, grader_name: str) -> list[tuple[KnownRun, str]]:
    """The confirmed known runs that say something about the grader, each with its hash."""
    found = []
    for path in known_run_files(suite.root_dir):
        try:
            known = parse_known_run(_load_toml(path), path)
        except (OSError, ValueError):
            # The eval's list of known runs and `sift validate` report it.
            continue
        digest = known_run_hash(known.folder)
        if digest and not known.suggested and known.grader in (None, grader_name):
            found.append((known, digest))
    return found


def _known_grade_dir(suite: SuiteSpec, grader_name: str, version: str, digest: str) -> Path:
    return suite.root_dir / ".sift" / "known-grades" / grader_name / version / digest


def require_judge_keys(suite: SuiteSpec, grader_name: str | None) -> None:
    """Without its key a judge ends in an error, after the other checks ran for nothing."""
    name = _grader_name(suite, grader_name)
    missing = {
        variable
        for check in suite.graders[name].checks
        if check.type == "decision_model"
        for variable in missing_variables(check.config)
    }
    if missing:
        raise ValueError(f"Nothing was graded: a check needs {', '.join(sorted(missing))}")


def grade_rounds(
    suite: SuiteSpec,
    *,
    grader_name: str | None = None,
    batch: str | None = None,
    judge: bool = False,
    all_rounds: bool = False,
    round_number: int | None = None,
    should_stop: Callable[[], bool] = lambda: False,
) -> RoundsGraded:
    """Grade the trials of one batch and the known runs under the newest rounds that lack
    a grade of them, or under the one numbered `round_number`.

    Judge checks cost a model call each, so they are asked only with `judge`.
    """
    name = _grader_name(suite, grader_name)
    if judge:
        require_judge_keys(suite, name)
    # So that what the eval is now is a round, and an older eval gets its rebuilt ones.
    store_versions(suite, list(suite.tasks.values()), "hand edit")
    _, trials = _batch_trials(suite, batch)
    known_runs = _known_runs(suite, name)
    rounds = _rounds(suite, name)
    if round_number is None:
        selected = rounds if all_rounds else rounds[-SHOWN_ROUNDS:]
    elif 0 <= round_number < len(rounds):
        selected = [rounds[round_number]]
    else:
        raise UnknownNameError(f"Grader {name!r} has no round {round_number}")
    graded = 0
    judge_calls: dict[Path, int] = {}
    with _scratch(suite) as scratch:
        restored: dict[str, tuple[GraderSpec, Path | None]] = {}

        def restore(manifest: dict[str, Any]) -> tuple[GraderSpec, Path | None]:
            version = manifest["version"]
            if version not in restored:
                restored[version] = _restore(suite, manifest, scratch / version)
            return restored[version]

        def is_done(grade_dir: Path) -> bool:
            if grade_dir in judge_calls:
                return True
            saved = _read_round_grade(grade_dir)
            if saved is None:
                return False
            lacking = _unanswered_judges(saved[0])
            if judge and lacking:
                return False
            judge_calls[grade_dir] = len(lacking)
            return True

        for one_round in reversed(selected):
            for run_dir, run in trials:
                manifest = one_round.versions.get(run.task)
                if should_stop() or manifest is None:
                    continue
                grade_dir = _grade_dir(run_dir, name, manifest["version"])
                if is_done(grade_dir):
                    continue
                grader, overlay = restore(manifest)
                judge_calls[grade_dir] = _grade_under(
                    suite, grader, overlay, manifest, run_dir, run, grade_dir, judge
                )
                graded += 1
            for known, digest in known_runs:
                manifest = one_round.versions.get(known.task)
                if should_stop() or manifest is None:
                    continue
                grade_dir = _known_grade_dir(suite, name, manifest["version"], digest)
                if (grade_dir / "error.json").is_file() or is_done(grade_dir):
                    continue
                grader, overlay = restore(manifest)
                judge_calls[grade_dir] = _grade_known_under(
                    suite, grader, overlay, manifest, known, grade_dir, judge
                )
                graded += 1
    return RoundsGraded(graded=graded, judge_calls=sum(judge_calls.values()))


def _incomplete(grader: GraderSpec, task: TaskSpec, manifest: dict[str, Any]) -> list[str]:
    if compute_grader_hash(grader, task=task, version="any")[0] == manifest["version"]:
        return []
    return ["the files sift kept do not make up the whole of this version"]


def _grade_known_under(
    suite: SuiteSpec,
    grader: GraderSpec,
    overlay: Path | None,
    manifest: dict[str, Any],
    known: KnownRun,
    grade_dir: Path,
    judge: bool,
) -> int:
    """As `_grade_under`, for a known run. Only the grade is kept, not the check logs."""
    try:
        run = RunRecord.from_dict(load_json(known.folder / "run.json"))
        task = _task_of(suite, run, grader, manifest, overlay)
        grade = grade_a_copy(
            suite, grader, known, task=task, judge_skip_note=None if judge else NOT_ASKED
        )
    except (ValueError, KeyError) as exc:
        # From what its files hold, which its hash covers: an edited run is tried again.
        said = f"could not be graded: {type(exc).__name__}: {exc}"
        atomic_write_json(grade_dir / "error.json", {"error": said})
        return 0
    caveats = _caveats(_stored_grader(suite, manifest), manifest)
    caveats += _incomplete(grader, task, manifest)
    extras = {"approximate": bool(caveats), "approximate_why": caveats}
    atomic_write_json(grade_dir / "grade.json", {**grade.to_dict(), **extras})
    return len(_unanswered_judges(grade))


def _known_wrong(known: KnownRun, grade: GradeRecord) -> list[str] | None:
    """The wrong answers of a grade, or None while an unasked judge could still change one."""
    unasked = {check.name for check in grade.checks if check.notes == NOT_ASKED}
    wrong = wrong_answers(known, grade)
    for name in unasked:
        wrong.pop(name, None)
    # A judge can turn a pass into a fail and nothing back: a fail or an error is settled.
    is_open = bool(unasked) and grade.verdict in ("pass", "uncertain")
    if is_open and known.verdict == "fail":
        wrong.pop(None, None)
    if wrong:
        return list(wrong.values())
    waits = not unasked.isdisjoint(known.checks) or (is_open and known.verdict is not None)
    return None if waits else []


def _grade_under(
    suite: SuiteSpec,
    grader: GraderSpec,
    overlay: Path | None,
    manifest: dict[str, Any],
    run_dir: Path,
    run: RunRecord,
    grade_dir: Path,
    judge: bool,
) -> int:
    """Write the trial's grade under one version and return the judge calls it lacks."""
    task = _task_of(suite, run, grader, manifest, overlay)
    grade = _current_grade(run_dir, grader, task)
    reused = grade is not None and not (judge and _unanswered_judges(grade))
    caveats = _caveats(_stored_grader(suite, manifest), manifest)
    if not reused:
        caveats += _incomplete(grader, task, manifest)
    extras = {"approximate": bool(caveats), "approximate_why": caveats}
    if reused:
        assert grade is not None
        with trial_grades_lock(run_dir):
            atomic_write_json(grade_dir / "grade.json", {**grade.to_dict(), **extras})
    else:
        grade, _ = grade_trial(
            suite,
            grader,
            run_dir,
            run,
            regrade=True,
            task=task,
            grade_dir=grade_dir,
            judge_skip_note=None if judge else NOT_ASKED,
            grade_extras=extras,
        )
    return len(_unanswered_judges(grade))


def _add_judges(
    judges: dict[tuple[str, str, str, str | None], JudgeCheck],
    suite: SuiteSpec,
    manifest: dict[str, Any],
    unanswered: list[str],
) -> None:
    if not unanswered:
        return
    for check in _stored_grader(suite, manifest).checks:
        if check.name in unanswered:
            asks = _judge(check)
            judges[(asks.check, asks.provider, asks.model, asks.endpoint)] = asks


def list_rounds(
    suite: SuiteSpec, *, grader_name: str | None = None, batch: str | None = None
) -> RoundList:
    """Every stored round of the grader with the verdicts of the batch and the known runs
    in it. Writes nothing."""
    name = _grader_name(suite, grader_name)
    batch, trials = _batch_trials(suite, batch)
    known_runs = _known_runs(suite, name)
    shown = []
    for one_round in reversed(_rounds(suite, name)):
        caveats: dict[str, None] = {}
        not_run: list[str] = []
        judges: dict[tuple[str, str, str, str | None], JudgeCheck] = {}
        judge_calls = 0
        verdicts = []
        known_answers = []
        for run_dir, run in trials:
            manifest = one_round.versions.get(run.task)
            if manifest is None:
                continue
            saved = _read_round_grade(_grade_dir(run_dir, name, manifest["version"]))
            if saved is None:
                caveats.update(dict.fromkeys(_caveats(_stored_grader(suite, manifest), manifest)))
            else:
                caveats.update(dict.fromkeys(saved[1]))
                unanswered = _unanswered_judges(saved[0])
                not_run += unanswered
                judge_calls += len(unanswered)
                _add_judges(judges, suite, manifest, unanswered)
            verdicts.append(
                RoundTrial(
                    task=run.task,
                    config_slug=run.config_slug,
                    trial_id=run.trial_id,
                    verdict=None if saved is None else saved[0].verdict,
                )
            )
        for known, digest in known_runs:
            manifest = one_round.versions.get(known.task)
            if manifest is None:
                continue
            grade_dir = _known_grade_dir(suite, name, manifest["version"], digest)
            saved = _read_round_grade(grade_dir)
            verdict = wrong = None
            if saved is not None:
                grade, why = saved
                caveats.update(dict.fromkeys(why))
                unanswered = _unanswered_judges(grade)
                judge_calls += len(unanswered)
                _add_judges(judges, suite, manifest, unanswered)
                verdict, wrong = grade.verdict, _known_wrong(known, grade)
            else:
                caveats.update(dict.fromkeys(_caveats(_stored_grader(suite, manifest), manifest)))
                if (grade_dir / "error.json").is_file():
                    wrong = [load_json(grade_dir / "error.json")["error"]]
            known_answers.append(
                RoundKnownRun(
                    task=known.task,
                    name=known.name,
                    expected_verdict=known.verdict,
                    expected_checks=dict(known.checks),
                    verdict=verdict,
                    wrong=wrong,
                )
            )
        shown.append(
            Round(
                number=one_round.number,
                made_at=one_round.made_at,
                why=one_round.why,
                proposal_id=one_round.proposal_id,
                rebuilt=one_round.rebuilt,
                approximate=bool(caveats),
                approximate_why=list(caveats),
                judge_checks_not_run=sorted(set(not_run)),
                judge_calls=judge_calls,
                judges=list(judges.values()),
                trials=verdicts,
                known_runs=known_answers,
            )
        )
    return RoundList(grader=name, batch_id=batch, rounds=shown)
