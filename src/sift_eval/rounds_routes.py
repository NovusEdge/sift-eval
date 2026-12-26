"""The routes of an eval's rounds: the verdicts under each version, and grading what lacks."""

from __future__ import annotations

from collections.abc import Callable

from fastapi import APIRouter, Request, Response

from sift_eval import api_models as models
from sift_eval.models import SuiteSpec
from sift_eval.rounds import (
    RoundList,
    grade_rounds,
    list_rounds,
    require_judge_keys,
    round_count,
)
from sift_eval.serve import _ApiError, _query_value
from sift_eval.serve_http import (
    _Body,
    _json_object,
    _json_reply,
    _load_eval,
    _query,
    _state,
)

rounds_router = APIRouter()


def _key(suite: SuiteSpec, grader: str, round_number: int | None) -> tuple[object, ...]:
    # One round has its own key: opening an old one must not stop the grading of the newest.
    return ("rounds", suite.root_dir, grader, round_number)


def _grader(suite: SuiteSpec, requested: object) -> str:
    name = requested or suite.default_grader
    if not isinstance(name, str) or name not in suite.graders:
        raise _ApiError(400, "unknown_grader", f"Eval has no grader named {name!r}")
    return name


def _shown(request: Request, suite: SuiteSpec, grader: str, batch: str | None) -> Response:
    listed: RoundList = list_rounds(suite, grader_name=grader, batch=batch)
    for round_number in (None, *(one.number for one in listed.rounds)):
        running = _state(request).grading.latest(_key(suite, grader, round_number))
        if running is None:
            continue
        if not running.done():
            listed.running = True
        elif not running.cancelled() and running.exception() is not None:
            listed.error = str(running.exception())
    return _json_reply(listed.model_dump())


@rounds_router.get("", response_model=RoundList)
def get_rounds(request: Request) -> Response:
    suite = _load_eval(request)
    query = _query(request)
    grader = _grader(suite, _query_value(query, "grader"))
    return _shown(request, suite, grader, _query_value(query, "batch"))


@rounds_router.post("", response_model=RoundList, openapi_extra=models.ROUNDS_BODY)
def post_rounds(request: Request, body: _Body) -> Response:
    """Starts grading. The same GET then shows how far it is."""
    suite, data = _load_eval(request), _json_object(request, body)
    grader = _grader(suite, data.get("grader"))
    batch = data.get("batch")
    if batch is not None and not isinstance(batch, str):
        raise _ApiError(400, "invalid_request", "Field 'batch' must be a string")
    judge, all_rounds = data.get("judge", False), data.get("all", False)
    if not isinstance(judge, bool) or not isinstance(all_rounds, bool):
        raise _ApiError(400, "invalid_request", "Fields 'judge' and 'all' must be true or false")
    round_number = data.get("round")
    if round_number is not None and (
        type(round_number) is not int or not 0 <= round_number < round_count(suite, grader)
    ):
        raise _ApiError(400, "invalid_request", "Field 'round' must be the number of a round")
    if judge:
        require_judge_keys(suite, grader)

    def work(should_stop: Callable[[], bool]) -> int:
        return grade_rounds(
            suite,
            grader_name=grader,
            batch=batch,
            judge=judge,
            all_rounds=all_rounds,
            round_number=round_number,
            should_stop=should_stop,
        ).graded

    _state(request).grading.ensure_running(
        _key(suite, grader, round_number), f"{batch}/{judge}/{all_rounds}", work
    )
    return _shown(request, suite, grader, batch)
