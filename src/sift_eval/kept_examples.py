"""The examples of an accepted proposal, kept as known runs, so that a later change that turns
one of them wrong is noticed."""

from __future__ import annotations

import tempfile
from collections.abc import Sequence
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from sift_eval.check_answers import Answer, Example, outcome
from sift_eval.known_runs import add_known_patch, add_known_run, load_known_runs
from sift_eval.models import SuiteSpec
from sift_eval.saved_trials import find_trial_dir
from sift_eval.store import KNOWN_DIR


class KeptExamples(BaseModel):
    # Part of a proposal's file, which has the same rule.
    model_config = ConfigDict(extra="forbid")

    kept: list[str] = []
    """The known runs that were added, as task/name."""
    not_kept: dict[str, str] = {}
    """Why a trial could not be kept, by task/config_slug/trial_id."""


def examples_to_keep(
    examples: Sequence[Example], answers: Sequence[Answer]
) -> dict[tuple[str, ...], list[Example]]:
    """By trial, those the check answered as the agent said it should. On another one either
    can be wrong, so accepting the change does not say what the right answer is."""
    by_trial: dict[tuple[str, ...], list[Example]] = {}
    for example in examples:
        if outcome(example, answers) == "right":
            by_trial.setdefault(example.key, []).append(example)
    return by_trial


def free_name(suite: SuiteSpec, task: str, trial_id: str) -> str:
    name, number = trial_id, 1
    while (suite.root_dir / KNOWN_DIR / task / name).exists():
        number += 1
        name = f"{trial_id}-{number}"
    return name


def keep_examples(
    suite: SuiteSpec, grader: str, examples: Sequence[Example], answers: Sequence[Answer]
) -> KeptExamples:
    """Only what single checks have to answer. That one check should pass on a trial does not
    make the whole trial good. `suite` has the grader as it was accepted."""
    result = KeptExamples()
    for key, of_trial in examples_to_keep(examples, answers).items():
        task, _, trial_id = key
        try:
            trial_dir = find_trial_dir(suite, *key)
            already = {
                check
                for known in load_known_runs(suite)
                if known.grader == grader and known.task == task and not known.suggested
                # With the number that free_name adds, or without.
                and known.name.startswith(trial_id)
                for check in known.checks
            }
            new = [example for example in of_trial if example.check not in already]
            if not new:
                continue
            folder = add_known_run(
                suite,
                free_name(suite, task, trial_id),
                trial_dir,
                why=" ".join(dict.fromkeys(example.why.strip() for example in new)),
                checks={example.check: example.expected for example in new},
                grader=grader,
            )
        except (OSError, ValueError, LookupError) as exc:
            # The change is accepted already, and the other examples can still be kept.
            result.not_kept["/".join(key)] = str(exc)
            continue
        result.kept.append(f"{task}/{folder.name}")
    return result


def keep_reference_patch(suite: SuiteSpec, task: str, grader: str, patch: str) -> KeptExamples:
    """The reference patch of an accepted task, as a run that has to pass."""
    result = KeptExamples()
    try:
        name = free_name(suite, task, "reference")
        with tempfile.TemporaryDirectory(prefix="sift-known-") as folder:
            file = Path(folder) / "reference.patch"
            file.write_bytes(patch.encode("utf-8"))
            add_known_patch(
                suite,
                name,
                task,
                file,
                why="The reference patch of the proposal that added the task, which a person read.",
                verdict="pass",
                grader=grader,
            )
    except (OSError, ValueError, LookupError) as exc:
        # The task is accepted already.
        result.not_kept[f"{task}/reference"] = str(exc)
        return result
    result.kept.append(f"{task}/{name}")
    return result
