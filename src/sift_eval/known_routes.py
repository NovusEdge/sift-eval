"""The routes of an eval's known runs: reading them, and confirming one an agent suggested."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request, Response

from sift_eval import api_models as models
from sift_eval.eval_hashes import known_run_hash
from sift_eval.known_runs import (
    KnownRun,
    KnownRunChangedError,
    KnownRunNotFoundError,
    confirm_known_run,
    find_known_run,
    known_run_files,
    parse_known_run,
)
from sift_eval.proposal_routes import _string
from sift_eval.saved_trials import read_text_if_exists, trial_diff
from sift_eval.serve import _ApiError
from sift_eval.serve_http import _Body, _json_object, _json_reply, _load_eval, _param
from sift_eval.store import _load_toml

known_router = APIRouter()
_KNOWN_RUN = "/{task:segment}/{name:segment}"


def _entry(known: KnownRun) -> dict[str, Any]:
    return {
        "task": known.task,
        "name": known.name,
        "why": known.why,
        "verdict": known.verdict,
        "checks": dict(known.checks),
        "grader": known.grader,
        "suggested": known.suggested,
        "has_steps": known.trial_folder is not None,
    }


def _detail(known: KnownRun) -> Response:
    return _json_reply(
        {
            **_entry(known),
            "digest": known_run_hash(known.folder),
            "diff": trial_diff(known.folder),
            "output": read_text_if_exists(known.folder / "output.txt"),
        }
    )


@known_router.get("", response_model=models.KnownRunList)
def list_known_runs(request: Request) -> Response:
    suite = _load_eval(request)
    runs, unreadable = [], []
    for path in known_run_files(suite.root_dir):
        try:
            runs.append(_entry(parse_known_run(_load_toml(path), path)))
        except (OSError, ValueError) as exc:
            # One damaged file must not hide the others.
            unreadable.append(str(exc))
    return _json_reply({"runs": runs, "unreadable": unreadable})


@known_router.get(_KNOWN_RUN, response_model=models.KnownRunDetail)
def get_known_run(request: Request) -> Response:
    try:
        return _detail(
            find_known_run(_load_eval(request), _param(request, "task"), _param(request, "name"))
        )
    except KnownRunNotFoundError as exc:
        raise _ApiError(404, "known_run_not_found", str(exc)) from exc


@known_router.post(
    _KNOWN_RUN + "/confirm",
    response_model=models.KnownRunDetail,
    openapi_extra=models.CONFIRM_BODY,
)
def post_known_run_confirm(request: Request, body: _Body) -> Response:
    """Makes a run that an agent suggested count."""
    suite, data = _load_eval(request), _json_object(request, body)
    task, name = _param(request, "task"), _param(request, "name")
    try:
        return _detail(confirm_known_run(suite, task, name, digest=_string(data, "digest")))
    except KnownRunNotFoundError as exc:
        raise _ApiError(404, "known_run_not_found", str(exc)) from exc
    except KnownRunChangedError as exc:
        raise _ApiError(409, "known_run_changed", str(exc)) from exc
