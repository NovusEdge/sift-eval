"""What the routes of `sift serve` share: reading a request, and building its answer.

Imports FastAPI, so only modules that hold routes import this one.
"""

from __future__ import annotations

import json
import threading
import urllib.parse
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Any

from fastapi import Depends, Request, Response
from starlette.convertors import Convertor, register_url_convertor

from sift_eval.eval_folders import (
    EvalInvalidError,
    EvalNameSharedError,
    EvalNotFoundError,
    TrialFiguresCache,
    load_eval,
    load_named_eval,
)
from sift_eval.models import SuiteSpec
from sift_eval.regrading import Background
from sift_eval.remembered_folders import same_folder
from sift_eval.serve import _DEFAULT_ERROR_CODES, _MAX_BODY_BYTES, _ApiError, _query_value

if TYPE_CHECKING:
    from sift_eval.agent_starter import Starter


class ServedFolders:
    """The paths a server serves. One can be added while requests run: the tuple is
    replaced, never changed, so a request that took it keeps a whole list."""

    def __init__(self, paths: Sequence[Path]) -> None:
        self.paths = tuple(paths)
        self._adding = threading.Lock()

    def add(self, folder: Path) -> Path:
        """Serve `folder`, unless it is served. Returns it as the server has it."""
        with self._adding:
            for served in self.paths:
                if same_folder(served, folder):
                    return served
            self.paths = (*self.paths, folder)
            return folder


@dataclass(frozen=True)
class ServeState:
    """What a server was started with, and what it keeps between requests."""

    folders: ServedFolders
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
    trial_figures_cache: TrialFiguresCache
    # None where the server takes no writes: an agent's answer is one.
    starter: Starter | None = None
    grading: Background = field(default_factory=Background)

    @property
    def served_paths(self) -> tuple[Path, ...]:
        return self.folders.paths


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


# What a handler reads from its request.


class _AnySegment(Convertor[str]):
    """One path segment, the empty one included, so that a handler refuses an empty name
    with the same error as any other bad name."""

    regex = "[^/]*"

    def convert(self, value: str) -> str:
        return value

    def to_string(self, value: str) -> str:
        return value


register_url_convertor("segment", _AnySegment())


def _param(request: Request, name: str) -> str:
    return urllib.parse.unquote(request.path_params[name])


def _state(request: Request) -> ServeState:
    return request.app.state.serve


def _query(request: Request) -> dict[str, list[str]]:
    return request.scope["sift.query"]


def _load_eval(request: Request) -> SuiteSpec:
    """The eval a request addresses: by name, or the one the server was started on."""
    state = _state(request)
    try:
        if "eval_name" in request.path_params:
            return load_named_eval(state.served_paths, _param(request, "eval_name"))
        if state.single_eval_dir is not None:
            return load_eval(state.single_eval_dir)
    except EvalNotFoundError as exc:
        raise _ApiError(404, "eval_not_found", str(exc)) from exc
    except EvalNameSharedError as exc:
        raise _ApiError(409, "eval_name_shared", str(exc)) from exc
    except EvalInvalidError as exc:
        raise _ApiError(500, "eval_invalid", str(exc)) from exc
    raise _ApiError(
        404,
        "not_found",
        "This route exists only when the server is started on one eval. "
        "List the evals at /api/evals and use /api/evals/<name>/...",
    )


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


_MAX_CANVAS_BYTES = 512 * 1024


async def _read_canvas_body(request: Request) -> bytes:
    if 0 <= _content_length(request) <= _MAX_CANVAS_BYTES:
        return await request.body()
    return b""


_CanvasBody = Annotated[bytes, Depends(_read_canvas_body)]


def _json_object(
    request: Request, body: bytes, *, max_bytes: int = _MAX_BODY_BYTES
) -> dict[str, Any]:
    """The request's body as a JSON object. Raises _ApiError for any other body."""
    content_length = _content_length(request)
    if content_length < 0:
        raise _ApiError(400, "invalid_request", "Missing or invalid Content-Length header")
    if content_length > max_bytes:
        raise _ApiError(413, "body_too_large", f"Request body exceeds {max_bytes // 1024}KB limit")
    try:
        data = json.loads(body.decode("utf-8"))
    # ValueError also covers a number with more digits than Python will convert.
    except (ValueError, RecursionError) as exc:
        raise _ApiError(400, "invalid_request", f"Malformed JSON body: {exc}") from exc
    if not isinstance(data, dict):
        raise _ApiError(400, "invalid_request", "Expected JSON object body")
    return data
