"""The routes, request guard and error answers of `sift serve`.

Imports FastAPI, so only `serve.create_server` imports this module: every other command
must start without it.
"""

from __future__ import annotations

import json
import mimetypes
import urllib.parse
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from starlette.convertors import Convertor, register_url_convertor
from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

# `serve._packaged_ui_dir` is looked up on the module at each request, so that a test
# can put its own UI in place of it.
from sift_eval import api_models as models
from sift_eval import serve
from sift_eval.metrics import build_report, current_grader_hash
from sift_eval.models import VALID_HUMAN_VERDICTS, RunRecord, SuiteSpec
from sift_eval.patch import read_patch
from sift_eval.serve import (
    _DEFAULT_ERROR_CODES,
    _DEFAULT_EVIDENCE_TRIALS,
    _LOAD_ERRORS,
    _MAX_BODY_BYTES,
    _MAX_EVIDENCE_TRIALS,
    _REVIEW_SAVE_WAIT_SECS,
    _UI_CONTENT_TYPES,
    _ApiError,
    _config_filters,
    _eval_definition,
    _eval_list_entry,
    _find_eval_folders,
    _is_loopback_host,
    _query_flag,
    _query_time,
    _query_value,
    _read_text_if_exists,
    _render_dashboard_html,
    _resolve_trial_dir,
    _TrialFiguresCache,
    _ui_file,
    _validate_trial_segments,
)
from sift_eval.store import (
    _validate_name,
    atomic_write_json,
    discover_runs,
    load_suite,
    read_grade,
    read_human_annotations,
    read_trace_jsonl,
    trial_grades_lock,
    utc_now_iso,
)
from sift_eval.ui_settings import (
    SETTINGS_FILE_NAME,
    SettingsChangedError,
    SettingsUnreadableError,
    document_tag,
    encode_document,
    read_document,
    replace_document,
)
from sift_eval.undecided import (
    INCOMPLETE_PREFIX,
    MATCH_EXACT,
    Decision,
    DecisionRefusedError,
    DecisionsFileError,
    behaviour_evidence,
    build_undecided,
    decision_entry,
    decisions_path,
    described_decision,
    load_decisions,
    parse_decision,
    record_gaps,
    remove_saved_decision,
    save_decision,
    saved_decisions_path,
)
from sift_eval.user_config import user_config_dir


@dataclass(frozen=True)
class ServeState:
    """What a server was started with, and what it keeps between requests."""

    served_paths: list[Path]
    single_eval_dir: Path | None
    """Set when the server was started on exactly one eval. Only then do the routes
    without an eval name, and the built-in page that calls them, exist. Decided once at
    start: a route that appeared or vanished as evals came and went would break an open
    page."""
    grader: str | None
    bound_to_loopback: bool
    accepts_writes: bool
    # Lives as long as the server. Handlers run in several threads: each reads or stores
    # one whole entry, so two may work out the same figures, and nothing is lost by that.
    trial_figures_cache: _TrialFiguresCache


# Answers.


def _reply(
    status: int,
    content_type: str,
    payload: bytes,
    *,
    no_store: bool = False,
    etag: str | None = None,
    extra_headers: Mapping[str, str] | None = None,
) -> Response:
    headers = [("Content-Type", content_type), ("Content-Length", str(len(payload)))]
    if no_store:
        headers.append(("Cache-Control", "no-store"))
    if etag is not None:
        headers.append(("ETag", f'"{etag}"'))
    headers.extend((extra_headers or {}).items())
    response = Response(payload, status_code=status)
    # Set whole, because Starlette's own header handling writes every name in lower case.
    response.raw_headers = [(name.encode(), value.encode("latin-1")) for name, value in headers]
    return response


def _json_reply(data: Any, status: int = 200, *, etag: str | None = None) -> Response:
    payload = json.dumps(data, indent=2, sort_keys=True).encode("utf-8")
    return _reply(status, "application/json; charset=utf-8", payload, no_store=True, etag=etag)


def _error_reply(
    status: int, message: str, code: str | None = None, *, etag: str | None = None
) -> Response:
    return _json_reply(
        {"error": message, "code": code or _DEFAULT_ERROR_CODES[status]}, status, etag=etag
    )


# The request guard, and the reading of the request target.


def _foreign_request_refusal(state: ServeState, request: Request) -> Response | None:
    """A 403 when another website's page could have sent this request.

    Nothing else stands between a page open in the user's browser and this server: it
    has no login, and a browser sends such a page's requests to 127.0.0.1 like any other.
    """
    host = request.headers.get("host", "")
    # A page on a domain its owner points at 127.0.0.1 is same-origin with this server
    # as far as the browser can tell, and could read every trial. Its requests still
    # carry that domain in Host.
    if state.bound_to_loopback and not _is_loopback_host(host):
        return _error_reply(
            403,
            "Refused: the Host header does not name this machine by a loopback name",
            "foreign_host",
        )
    if request.method not in ("POST", "PUT"):
        return None
    # Off loopback the Host check above is not made, so a page that points its own
    # domain at this address passes the Origin rule below. Nothing would stop its writes.
    if not state.accepts_writes:
        return _error_reply(
            403,
            "Refused: this server is bound to a non-loopback address and accepts no "
            "writes. Start it with --allow-remote-writes to accept them",
            "remote_writes_off",
        )
    # A browser puts the sending page's origin on every POST, and only a page this
    # server (or a proxy in front of it) served has an origin equal to Host.
    try:
        origin = urllib.parse.urlsplit(request.headers.get("origin", "")).netloc
    except ValueError:
        # Not a URL at all, such as `http://[bad`.
        origin = ""
    if not origin or origin.lower() != host.lower():
        return _error_reply(
            403,
            "Refused: a write needs an Origin header that matches the Host header",
            "foreign_origin",
        )
    return None


def _route_path(segments: list[str]) -> str:
    """The path the router matches: the segments joined, with each segment's own `/` kept
    escaped so that it stays one segment. A newline is escaped because the router's `$`
    would match before it. `_param` undoes this."""
    escaped = (s.replace("%", "%25").replace("/", "%2F").replace("\n", "%0A") for s in segments)
    return "/" + "/".join(escaped)


def _param(request: Request, name: str) -> str:
    return urllib.parse.unquote(request.path_params[name])


class _AnySegment(Convertor[str]):
    """One path segment, the empty one included, so that a handler refuses an empty name
    with the same error as any other bad name."""

    regex = "[^/]*"

    def convert(self, value: str) -> str:
        return value

    def to_string(self, value: str) -> str:
        return value


register_url_convertor("segment", _AnySegment())


class _Guard:
    """Runs before routing: refuses foreign requests, parses the request target, and
    answers for whatever a handler raised."""

    def __init__(self, app: ASGIApp, state: ServeState) -> None:
        self.app = app
        self.state = state

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        response_started = False

        async def tracked_send(message: Message) -> None:
            nonlocal response_started
            response_started = True
            await send(message)

        try:
            refusal = self._admit(scope)
            if refusal is not None:
                await refusal(scope, receive, send)
                return
            await self.app(scope, receive, tracked_send)
        except Exception as exc:  # noqa: BLE001
            # Whatever a handler raised, the client gets an answer and the server lives on.
            if not response_started:
                await _error_reply(500, f"Internal server error: {exc}")(scope, receive, send)

    def _admit(self, scope: Scope) -> Response | None:
        request = Request(scope)
        refusal = _foreign_request_refusal(self.state, request)
        if refusal is not None:
            return refusal
        if request.method not in ("GET", "POST", "PUT"):
            return _error_reply(501, f"Unsupported method ({request.method!r})", "unsupported_method")

        target = scope["raw_path"].decode("latin-1") + "?" + scope["query_string"].decode("latin-1")
        # Read as a path, not as `//host/path`.
        if target.startswith("//"):
            target = "/" + target.lstrip("/")
        parsed = urllib.parse.urlsplit(target)
        if not parsed.path.startswith("/"):
            return _error_reply(404, "Not found")
        # Split before unquoting, so an encoded slash stays inside its segment.
        segments = [urllib.parse.unquote(s) for s in parsed.path.split("/")[1:]]
        scope["sift.segments"] = segments
        scope["sift.query"] = urllib.parse.parse_qs(parsed.query, keep_blank_values=False)
        scope["path"] = _route_path(segments)
        return None


def _unmatched(request: Request) -> _ApiError:
    """The error for a request that no route takes."""
    segments = request.scope["sift.segments"]
    if segments[0] == "api":
        route = segments[3:] if segments[1:2] == ["evals"] and len(segments) > 2 else segments[1:]
        if route[:1] == ["trial"] and ("." in route[1:] or ".." in route[1:]):
            return _ApiError(400, "invalid_request", "Invalid trial path")
    return _ApiError(404, "not_found", "Not found")


async def _handle_error(request: Request, exc: Exception) -> Response:
    # The router raises HTTPException for a path or method it has no route for.
    if isinstance(exc, HTTPException):
        exc = _unmatched(request)
    if isinstance(exc, _ApiError):
        return _error_reply(exc.status, str(exc), exc.code)
    return _error_reply(400, str(exc), "invalid_request")


# What a handler reads from its request.


def _state(request: Request) -> ServeState:
    return request.app.state.serve


def _query(request: Request) -> dict[str, list[str]]:
    return request.scope["sift.query"]


def _load_eval(request: Request) -> SuiteSpec:
    """The eval a request addresses: by name, or the one the server was started on."""
    state = _state(request)
    if "eval_name" not in request.path_params:
        if state.single_eval_dir is None:
            raise _ApiError(
                404,
                "not_found",
                "This route exists only when the server is started on one eval. "
                "List the evals at /api/evals and use /api/evals/<name>/...",
            )
        eval_dir = state.single_eval_dir
    else:
        eval_name = _param(request, "eval_name")
        matches = [f for f in _find_eval_folders(state.served_paths) if f.name == eval_name]
        if not matches:
            raise _ApiError(404, "eval_not_found", f"No eval named {eval_name!r}")
        if matches[0].error is not None:
            raise _ApiError(409, "eval_name_shared", matches[0].error)
        eval_dir = matches[0].path
    try:
        return load_suite(eval_dir)
    except _LOAD_ERRORS as exc:
        raise _ApiError(500, "eval_invalid", f"Cannot load {eval_dir}: {exc}") from exc


def _load_eval_and_grader(request: Request) -> tuple[SuiteSpec, str]:
    """For the routes that read grades, which are the only ones that look at `?grader=`."""
    suite = _load_eval(request)
    requested = _query_value(_query(request), "grader")
    if requested is None:
        return suite, _state(request).grader or suite.default_grader
    # The name becomes part of a path under the trial's folder, so only a grader the
    # eval defines is accepted from a request.
    if requested not in suite.graders:
        raise _ApiError(400, "unknown_grader", f"Eval has no grader named {requested!r}")
    return suite, requested


def _content_length(request: Request) -> int:
    try:
        return int(request.headers.get("content-length", ""))
    except ValueError:
        return -1


async def _read_body(request: Request) -> bytes:
    """The body, when its stated length is one a handler accepts.

    Read on the event loop, so that a client that sends it slowly holds no handler thread.
    """
    if 0 <= _content_length(request) <= _MAX_BODY_BYTES:
        return await request.body()
    return b""


_Body = Annotated[bytes, Depends(_read_body)]


def _json_object(request: Request, body: bytes) -> dict[str, Any]:
    """The request's body as a JSON object. Raises _ApiError for any other body."""
    content_length = _content_length(request)
    if content_length < 0:
        raise _ApiError(400, "invalid_request", "Missing or invalid Content-Length header")
    if content_length > _MAX_BODY_BYTES:
        raise _ApiError(413, "body_too_large", "Request body exceeds 64KB limit")
    try:
        data = json.loads(body.decode("utf-8"))
    # ValueError also covers a number with more digits than Python will convert.
    except (ValueError, RecursionError) as exc:
        raise _ApiError(400, "invalid_request", f"Malformed JSON body: {exc}") from exc
    if not isinstance(data, dict):
        raise _ApiError(400, "invalid_request", "Expected JSON object body")
    return data


# Settings routes.


def _preferences_path() -> Path:
    try:
        return user_config_dir() / SETTINGS_FILE_NAME
    except RuntimeError as exc:
        raise _ApiError(500, "no_home_folder", str(exc)) from exc


def _get_document(path: Path) -> Response:
    """One `ui.json`, with the ETag a write of it has to name."""
    try:
        payload = read_document(path)
    except SettingsUnreadableError as exc:
        raise _ApiError(500, "settings_unreadable", str(exc)) from exc
    return _reply(
        200,
        "application/json; charset=utf-8",
        payload,
        no_store=True,
        etag=document_tag(payload),
    )


def _put_document(request: Request, body: bytes, path: Path) -> Response:
    """Replace one `ui.json`, and only the version the request's If-Match names."""
    document = _json_object(request, body)
    if_match = request.headers.get("if-match")
    if if_match is None:
        raise _ApiError(
            428, "precondition_required", "A write needs If-Match with the ETag last read"
        )
    try:
        payload = encode_document(document)
    except ValueError as exc:
        raise _ApiError(400, "invalid_request", f"Cannot store the body: {exc}") from exc
    try:
        replace_document(path, payload, if_match.strip().strip('"'))
    except SettingsUnreadableError as exc:
        raise _ApiError(500, "settings_unreadable", str(exc)) from exc
    except SettingsChangedError as exc:
        return _error_reply(412, str(exc), "settings_changed", etag=exc.current_tag)
    return _json_reply({"saved": True}, etag=document_tag(payload))


# Routes of the server as a whole.

server_router = APIRouter()


@server_router.get("/api/evals", response_model=models.EvalList)
def list_evals(request: Request) -> Response:
    state = _state(request)
    entries = [
        _eval_list_entry(folder, state.grader, state.trial_figures_cache)
        for folder in _find_eval_folders(state.served_paths)
    ]
    return _json_reply({"evals": entries})


@server_router.get("/api/preferences", response_model=dict[str, Any])
def get_preferences() -> Response:
    return _get_document(_preferences_path())


@server_router.put(
    "/api/preferences", response_model=models.Saved, openapi_extra=models.DOCUMENT_BODY
)
def put_preferences(request: Request, body: _Body) -> Response:
    return _put_document(request, body, _preferences_path())


# Routes of one eval, mounted under /api/evals/<name> and, for the eval the server was
# started on, under /api.

eval_router = APIRouter()


@eval_router.get("/settings", response_model=dict[str, Any])
def get_settings(request: Request) -> Response:
    return _get_document(_load_eval(request).root_dir / SETTINGS_FILE_NAME)


@eval_router.put("/settings", response_model=models.Saved, openapi_extra=models.DOCUMENT_BODY)
def put_settings(request: Request, body: _Body) -> Response:
    return _put_document(request, body, _load_eval(request).root_dir / SETTINGS_FILE_NAME)


@eval_router.get("/definition", response_model=models.EvalDefinition)
def get_definition(request: Request) -> Response:
    return _json_reply(_eval_definition(_load_eval(request)))


@eval_router.get("/summary", response_model=models.Summary)
def get_summary(request: Request) -> Response:
    suite, grader_name = _load_eval_and_grader(request)
    query = _query(request)
    report = build_report(
        suite,
        grader_name=grader_name,
        **_config_filters(query),
        batch=_query_value(query, "batch"),
        experiment=_query_value(query, "experiment"),
        agent=_query_value(query, "agent"),
        since=_query_time(query, "since"),
        until=_query_time(query, "until"),
    )
    task_names = set(suite.tasks.keys())
    for cfg_report in report["configs"].values():
        task_names.update(cfg_report.get("tasks", {}).keys())
    return _json_reply(
        {
            **report,
            "suite": suite.name,
            "grader": grader_name,
            "tasks": sorted(task_names),
            "configs": report["configs"],
        }
    )


@eval_router.get("/trials", response_model=models.TrialList)
def list_trials(request: Request) -> Response:
    suite, grader_name = _load_eval_and_grader(request)
    query = _query(request)
    task_filter = _query_value(query, "task")
    verdict_filter = _query_value(query, "verdict")
    status_filter = _query_value(query, "status")

    runs, _ = discover_runs(
        suite.runs_dir,
        suite.name,
        tasks=[task_filter] if task_filter else None,
        **_config_filters(query),
        batch=_query_value(query, "batch"),
        experiment=_query_value(query, "experiment"),
        agent=_query_value(query, "agent"),
        since=_query_time(query, "since"),
        until=_query_time(query, "until"),
    )

    items: list[dict[str, Any]] = []
    for trial_dir, run in runs:
        if status_filter is not None and run.status != status_filter:
            continue
        grade = read_grade(trial_dir, grader_name) if run.status != "infra_error" else None
        verdict = grade.verdict if grade is not None else "ungraded"
        if verdict_filter is not None and verdict != verdict_filter:
            continue
        raw_cost = (run.usage or {}).get("cost_usd")
        cost_usd = (
            float(raw_cost)
            if isinstance(raw_cost, (int, float)) and not isinstance(raw_cost, bool)
            else None
        )
        items.append(
            {
                "task": run.task,
                "config": run.config,
                "config_slug": run.config_slug,
                "trial_id": run.trial_id,
                "batch_id": run.batch_id,
                "experiment": run.experiment,
                "agent_id": run.agent_id,
                "status": run.status,
                "verdict": verdict,
                "duration_ms": run.duration_ms,
                "cost_usd": cost_usd,
                "started_at": run.started_at,
                "human_annotations_count": len(read_human_annotations(trial_dir)),
                "record_gaps": record_gaps(trial_dir, run),
            }
        )

    items.sort(
        key=lambda it: (it["started_at"], it["task"], it["config_slug"], it["trial_id"]),
        reverse=True,
    )
    # The named route wraps the list so that fields can be added beside it.
    return _json_reply({"trials": items} if "eval_name" in request.path_params else items)


# Undecided behaviours.


def _undecided_report(request: Request, *, with_verdicts: bool) -> Response:
    suite, grader_name = _load_eval_and_grader(request)
    query = _query(request)
    task = _query_value(query, "task")
    try:
        report = build_undecided(
            suite,
            grader_name,
            tasks=[task] if task else None,
            **_config_filters(query),
            batch=_query_value(query, "batch"),
            experiment=_query_value(query, "experiment"),
            agent=_query_value(query, "agent"),
            since=_query_time(query, "since"),
            until=_query_time(query, "until"),
            with_verdicts=with_verdicts,
            with_decided=_query_flag(query, "decided"),
        )
    except DecisionsFileError as exc:
        raise _ApiError(500, "decisions_invalid", str(exc)) from exc
    return _json_reply(report)


@eval_router.get("/undecided", response_model=models.UndecidedReport)
def get_undecided(request: Request) -> Response:
    return _undecided_report(request, with_verdicts=False)


@eval_router.get("/undecided/grades", response_model=models.UndecidedReport)
def get_undecided_grades(request: Request) -> Response:
    return _undecided_report(request, with_verdicts=True)


@eval_router.get("/undecided/evidence", response_model=models.BehaviourEvidence)
def get_evidence(request: Request) -> Response:
    suite, grader_name = _load_eval_and_grader(request)
    query = _query(request)
    task = _query_value(query, "task")
    # Not trimmed: `src/b.py ` with a space after it is another file than `src/b.py`.
    behaviour = (query.get("behaviour") or [""])[0]
    if task is None or not behaviour:
        raise _ApiError(400, "invalid_request", "Evidence needs ?task= and ?behaviour=")
    raw_limit = _query_value(query, "limit") or str(_DEFAULT_EVIDENCE_TRIALS)
    if not raw_limit.isascii() or not raw_limit.isdigit() or len(raw_limit) > 9:
        raise _ApiError(400, "invalid_request", "?limit= is not a count of trials")
    evidence = behaviour_evidence(
        suite,
        grader_name,
        task,
        behaviour,
        limit=min(int(raw_limit), _MAX_EVIDENCE_TRIALS),
        **_config_filters(query),
        batch=_query_value(query, "batch"),
        experiment=_query_value(query, "experiment"),
        agent=_query_value(query, "agent"),
        since=_query_time(query, "since"),
        until=_query_time(query, "until"),
    )
    return _json_reply(evidence)


# Decisions.


def _decision_in_body(
    request: Request, body: bytes, suite: SuiteSpec, grader_name: str
) -> Decision:
    try:
        return parse_decision(suite, grader_name, _json_object(request, body))
    except DecisionRefusedError as exc:
        raise _ApiError(400, "invalid_request", str(exc)) from exc


@eval_router.get("/decisions", response_model=models.DecisionList)
def list_decisions(request: Request) -> Response:
    suite, grader_name = _load_eval_and_grader(request)
    try:
        decisions, stale = load_decisions(suite, grader_name)
    except DecisionsFileError as exc:
        raise _ApiError(500, "decisions_invalid", str(exc)) from exc
    entries = [
        {**described_decision(decision), "stale": is_stale}
        for found, is_stale in ((decisions, False), (stale, True))
        for decision in found
    ]
    return _json_reply(
        {
            "grader": grader_name,
            "decisions_file": str(decisions_path(suite, grader_name)),
            "saved_decisions_file": str(saved_decisions_path(suite, grader_name)),
            "decisions": sorted(entries, key=lambda entry: entry["behaviour"]),
        }
    )


@eval_router.post(
    "/decisions", response_model=models.Decision, openapi_extra=models.DECISION_BODY
)
def post_decision(request: Request, body: _Body) -> Response:
    suite, grader_name = _load_eval_and_grader(request)
    decision = _decision_in_body(request, body, suite, grader_name)
    try:
        saved = save_decision(suite, grader_name, decision)
    except DecisionsFileError as exc:
        raise _ApiError(500, "decisions_invalid", str(exc)) from exc
    return _json_reply(decision_entry(saved))


@eval_router.post(
    "/decisions/coverage",
    response_model=models.DecisionCoverage,
    openapi_extra=models.DECISION_BODY,
)
def post_decision_coverage(request: Request, body: _Body) -> Response:
    """What saving the decision in the body would take off the undecided list. Saves nothing."""
    suite, grader_name = _load_eval_and_grader(request)
    decision = _decision_in_body(request, body, suite, grader_name)
    try:
        report = build_undecided(suite, grader_name, tasks=decision.tasks or None)
    except DecisionsFileError as exc:
        raise _ApiError(500, "decisions_invalid", str(exc)) from exc
    covered = [
        {"task": task, "behaviour": row["behaviour"], "trials": row["trials"]}
        for task, entry in report["tasks"].items()
        for row in entry["undecided"]
        if not row["behaviour"].startswith(INCOMPLETE_PREFIX)
        and decision.covers(row["behaviour"], task)
    ]
    return _json_reply({"covered": covered})


@eval_router.post(
    "/decisions/remove", response_model=models.Removed, openapi_extra=models.REMOVAL_BODY
)
def post_decision_removal(request: Request, body: _Body) -> Response:
    suite, grader_name = _load_eval_and_grader(request)
    data = _json_object(request, body)
    behaviour, match, tasks = (
        data.get("behaviour"),
        data.get("match", MATCH_EXACT),
        data.get("tasks") or [],
    )
    is_name_list = isinstance(tasks, list) and all(isinstance(t, str) for t in tasks)
    if not isinstance(behaviour, str) or not isinstance(match, str) or not is_name_list:
        raise _ApiError(
            400, "invalid_request", "Expected 'behaviour', and optionally 'match' and 'tasks'"
        )
    try:
        removed = remove_saved_decision(suite, grader_name, behaviour, match=match, tasks=tasks)
    except DecisionRefusedError as exc:
        raise _ApiError(400, "invalid_request", str(exc)) from exc
    except DecisionsFileError as exc:
        raise _ApiError(500, "decisions_invalid", str(exc)) from exc
    if not removed:
        raise _ApiError(
            404,
            "decision_not_found",
            f"No saved decision for {behaviour!r} with that match and those tasks. "
            "A decision in the hand-edited file is removed there",
        )
    return _json_reply({"removed": True})


# One trial.

_TRIAL_PATH = "/trial/{task:segment}/{config_slug:segment}/{trial_id:segment}"


def _trial_segments(request: Request) -> tuple[str, str, str]:
    try:
        return _validate_trial_segments(
            _param(request, "task"),
            _param(request, "config_slug"),
            _param(request, "trial_id"),
        )
    except ValueError as exc:
        raise _ApiError(400, "invalid_request", str(exc)) from exc


def _trial_dir(suite: SuiteSpec, segments: tuple[str, str, str]) -> Path:
    try:
        return _resolve_trial_dir(suite.runs_dir, suite.name, *segments)
    except ValueError as exc:
        raise _ApiError(400, "invalid_request", str(exc)) from exc


@eval_router.get(_TRIAL_PATH, response_model=models.TrialDetail)
def get_trial(request: Request) -> Response:
    suite, grader_name = _load_eval_and_grader(request)
    trial_dir = _trial_dir(suite, _trial_segments(request))

    run_json = trial_dir / "run.json"
    if not run_json.is_file():
        raise _ApiError(404, "trial_not_found", "Trial not found")

    run = RunRecord.from_dict(json.loads(run_json.read_text(encoding="utf-8")))
    grade = read_grade(trial_dir, grader_name) if run.status != "infra_error" else None
    grader_spec = suite.graders.get(grader_name)
    is_stale = (
        grade is not None
        and grader_spec is not None
        and grade.grader_hash
        != current_grader_hash(suite, grader_spec, run.task, run.task_snapshot)
    )

    patch_path = trial_dir / "diff.patch"
    return _json_reply(
        {
            "run": {**run.to_dict(), "agent_id": run.agent_id},
            "grade": grade.to_dict() if grade is not None else None,
            "stale": is_stale,
            # read_patch keeps a carriage return inside a line from becoming a line break,
            # which a diff viewer would show as lines the agent never changed.
            "diff": read_patch(patch_path) if patch_path.is_file() else "",
            "output": _read_text_if_exists(trial_dir / "output.txt"),
            "stderr": _read_text_if_exists(trial_dir / "stderr.txt"),
            "trace": read_trace_jsonl(trial_dir / "trace.jsonl"),
            "human_annotations": read_human_annotations(trial_dir),
        }
    )


@eval_router.post(
    _TRIAL_PATH + "/annotate",
    response_model=models.HumanAnnotation,
    openapi_extra=models.REVIEW_BODY,
)
def post_annotation(request: Request, body: _Body) -> Response:
    suite = _load_eval(request)
    segments = _trial_segments(request)
    data = _json_object(request, body)
    trial_dir = _trial_dir(suite, segments)

    if not (trial_dir / "run.json").is_file():
        raise _ApiError(404, "trial_not_found", "Trial not found")

    reviewer_raw = data.get("reviewer")
    if not isinstance(reviewer_raw, str):
        raise _ApiError(400, "invalid_request", "Field 'reviewer' must be a string")
    try:
        reviewer = _validate_name(reviewer_raw, "reviewer")
    except ValueError as exc:
        raise _ApiError(400, "invalid_request", str(exc)) from exc

    verdict = data.get("verdict")
    if not isinstance(verdict, str) or verdict not in VALID_HUMAN_VERDICTS:
        raise _ApiError(
            400, "invalid_request", "Field 'verdict' must be one of: pass, fail, uncertain"
        )

    notes = data.get("notes", "")
    if notes is None:
        notes = ""
    if not isinstance(notes, str):
        raise _ApiError(400, "invalid_request", "Field 'notes' must be a string")

    annotation = {
        "reviewer": reviewer,
        "verdict": verdict,
        "notes": notes,
        "annotated_at": utc_now_iso(),
    }
    try:
        # A short wait covers another review being saved. A grading holds the lock
        # for as long as its checks run, which a request cannot wait out.
        with trial_grades_lock(trial_dir, wait_secs=_REVIEW_SAVE_WAIT_SECS):
            # Resolved under the lock: while a check runs, `grades` can be a link.
            human_dir = (trial_dir / "grades" / "_human").resolve()
            target = (human_dir / f"{reviewer}.json").resolve()
            if not target.is_relative_to(human_dir):
                raise _ApiError(400, "invalid_request", "Invalid reviewer path")
            atomic_write_json(target, annotation)
    except BlockingIOError:
        raise _ApiError(
            409,
            "trial_being_graded",
            "This trial is being graded. Save the review again once the grading is done.",
        ) from None
    return _json_reply(annotation)


# The web UI, and the built-in page. Last, so that every API route is tried first.

page_router = APIRouter()


def _ui_reply(ui_dir: Path, segments: list[str]) -> Response:
    file = _ui_file(ui_dir, segments)
    content_type = (
        _UI_CONTENT_TYPES.get(file.suffix)
        or mimetypes.guess_type(file.name)[0]
        or "application/octet-stream"
    )
    headers = {"X-Content-Type-Options": "nosniff"}
    # index.html names the hashed assets of one build, so it must be asked for again.
    is_index = file.name == "index.html"
    if not is_index and segments[0] == "assets":
        headers["Cache-Control"] = "public, max-age=31536000, immutable"
    return _reply(200, content_type, file.read_bytes(), no_store=is_index, extra_headers=headers)


@page_router.get("/{rest:path}")
def get_page(request: Request) -> Response:
    segments = request.scope["sift.segments"]
    if segments[0] != "api":
        ui_dir = serve._packaged_ui_dir()
        if (ui_dir / "index.html").is_file():
            return _ui_reply(ui_dir, segments)
        if segments == [""]:
            suite = _load_eval(request)
            body = _render_dashboard_html(suite.name).encode("utf-8")
            return _reply(200, "text/html; charset=utf-8", body, no_store=True)
    raise _unmatched(request)


def build_app(state: ServeState) -> FastAPI:
    app = FastAPI(
        # FastAPI's schema and docs pages would take addresses that belong to the UI.
        openapi_url=None,
        docs_url=None,
        redoc_url=None,
        redirect_slashes=False,
        # The names the schema's operations, and so the generated types, go by.
        generate_unique_id_function=lambda route: route.name,
        responses={"4XX": {"model": models.ErrorAnswer}, "5XX": {"model": models.ErrorAnswer}},
        # A request names the eval and the trial read, and none of that may leave the
        # machine because the environment configures an OpenTelemetry exporter.
        telemetry={
            "auto_configure": False,
            "tracing": False,
            "metrics": False,
            "logs": False,
        },
    )
    app.state.serve = state
    app.add_middleware(_Guard, state=state)
    for error in (_ApiError, HTTPException, RequestValidationError):
        app.add_exception_handler(error, _handle_error)
    app.include_router(server_router)
    app.include_router(eval_router, prefix="/api/evals/{eval_name:segment}")
    # The same routes without the eval's name: the schema describes the named ones.
    app.include_router(eval_router, prefix="/api", include_in_schema=False)
    app.include_router(page_router, include_in_schema=False)
    return app
