from __future__ import annotations

import html
import importlib.resources
import ipaddress
import json
import mimetypes
import urllib.parse
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, cast

from sift_eval.metrics import build_report, current_grader_hash
from sift_eval.models import VALID_HUMAN_VERDICTS, GraderSpec, RunRecord, SuiteSpec
from sift_eval.patch import read_patch
from sift_eval.store import (
    _validate_name,
    atomic_write_json,
    discover_runs,
    load_suite,
    parse_time,
    read_grade,
    read_human_annotations,
    read_suite_name,
    read_trace_jsonl,
    run_dir_for,
    saved_trials_fingerprint,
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
from sift_eval.verdict import outcome_observers

_DEFAULT_EVIDENCE_TRIALS = 5
_MAX_EVIDENCE_TRIALS = 50

_MAX_BODY_BYTES = 64 * 1024
_REVIEW_SAVE_WAIT_SECS = 1.0

# Windows takes these from the registry, where another program can have changed them, and a
# browser refuses to run a module script that does not come as JavaScript.
_UI_CONTENT_TYPES = {
    ".css": "text/css",
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript",
    ".svg": "image/svg+xml",
}


def _packaged_ui_dir() -> Path:
    """Where the installed package carries the web UI. A build without it has no such folder."""
    return Path(str(importlib.resources.files("sift_eval") / "ui"))


def _ui_file(ui_dir: Path, segments: list[str]) -> Path:
    """The file in `ui_dir` that a request path names, or index.html for a screen's path."""
    index = ui_dir / "index.html"
    # Refused before the filesystem is asked: on Windows, resolving `\\host\share` connects
    # to that host, and a drive letter replaces `ui_dir`.
    if any(s == ".." or any(char in s for char in "/\\:\0") for s in segments):
        return index
    try:
        root = ui_dir.resolve()
        named = root.joinpath(*segments).resolve()
        if named.is_relative_to(root) and named.is_file():
            return named
    except OSError:
        # Such as a name longer than the filesystem allows.
        pass
    return index


def _validate_config_slug(slug: str) -> str:
    if "@" in slug:
        base, model = slug.split("@", 1)
        _validate_name(base, "config")
        _validate_name(model, "model")
        return slug
    return _validate_name(slug, "config_slug")


def _validate_trial_segments(task: str, config_slug: str, trial_id: str) -> tuple[str, str, str]:
    return (
        _validate_name(task, "task"),
        _validate_config_slug(config_slug),
        _validate_name(trial_id, "trial_id"),
    )


def _query_value(query: dict[str, list[str]], name: str) -> str | None:
    """The first value of a query parameter, or None when it is absent or blank."""
    return (query.get(name) or [""])[0].strip() or None


def _query_flag(query: dict[str, list[str]], name: str) -> bool:
    """Whether a query parameter asks for something: `1` or `true`, and absent means no."""
    value = (_query_value(query, name) or "false").lower()
    if value not in ("1", "true", "0", "false"):
        raise _ApiError(400, "invalid_request", f"?{name}= takes 1 or 0, not {value!r}")
    return value in ("1", "true")


def _config_filters(query: dict[str, list[str]]) -> dict[str, list[str] | None]:
    """`?config=` takes a config with its `name@model` variants, `?config_slug=` one slug."""
    config = _query_value(query, "config")
    config_slug = _query_value(query, "config_slug")
    return {
        "configs": [config] if config else None,
        "config_slugs": [config_slug] if config_slug else None,
    }


def _read_text_if_exists(path: Path) -> str:
    if not path.is_file():
        return ""
    return path.read_text(encoding="utf-8", errors="replace")


def _resolve_trial_dir(
    runs_dir: Path, suite_name: str, task: str, config_slug: str, trial_id: str
) -> Path:
    suite_root = (runs_dir / suite_name).resolve()
    trial_dir = run_dir_for(runs_dir, suite_name, task, config_slug, trial_id).resolve()
    if not trial_dir.is_relative_to(suite_root):
        raise ValueError("Trial path escapes suite runs directory")
    return trial_dir


def _is_loopback_host(host_header: str) -> bool:
    """Whether a Host header names this machine by a loopback name: localhost or a loopback IP."""
    try:
        name = urllib.parse.urlsplit(f"//{host_header}").hostname or ""
    except ValueError:
        return False
    if name == "localhost":
        return True
    try:
        return ipaddress.ip_address(name).is_loopback
    except ValueError:
        return False


@dataclass(frozen=True)
class _EvalFolder:
    """A folder with an `eval.toml`, found under the served paths."""

    path: Path
    name: str | None
    """None when `eval.toml` could not be read."""
    error: str | None
    """Why the eval cannot be served by name, when it cannot."""


# What reading an eval's files or saved trials raises when one is missing, unreadable,
# malformed, or holds a value of the wrong type. One such eval must not stop the others
# from being listed.
_LOAD_ERRORS = (OSError, ValueError, KeyError, TypeError, AttributeError)


def _has_eval_toml(folder: Path) -> bool:
    try:
        return (folder / "eval.toml").is_file()
    except OSError:
        # A folder the user may not enter.
        return False


def _find_eval_folders(served_paths: Sequence[Path]) -> list[_EvalFolder]:
    """Every eval under the served paths: a path that is an eval, or its direct children that are.

    Looked up again on each request, so an eval added or removed while the server runs
    needs no restart. Two evals with one name cannot be told apart in a URL, so both
    carry an error.
    """
    folders: list[Path] = []
    for served in served_paths:
        if _has_eval_toml(served):
            candidates = [served]
        else:
            try:
                candidates = sorted(c for c in served.iterdir() if _has_eval_toml(c))
            except OSError:
                candidates = []
        for candidate in candidates:
            # Resolved, so that an eval reached by two paths, such as a symlink beside
            # it, is one eval and not two that share a name.
            folder = candidate.resolve()
            if folder not in folders:
                folders.append(folder)

    found: list[_EvalFolder] = []
    paths_by_name: dict[str, list[Path]] = {}
    for folder in folders:
        try:
            name = read_suite_name(folder)
        except _LOAD_ERRORS as exc:
            found.append(_EvalFolder(folder, None, str(exc)))
            continue
        found.append(_EvalFolder(folder, name, None))
        paths_by_name.setdefault(name, []).append(folder)

    for index, entry in enumerate(found):
        sharing = paths_by_name.get(entry.name or "", [])
        if len(sharing) > 1:
            listed = ", ".join(str(path) for path in sharing)
            found[index] = replace(entry, error=f"Name {entry.name!r} is shared by: {listed}")
    return sorted(found, key=lambda entry: (entry.name or "", str(entry.path)))


def _project_name(folder: Path) -> str:
    """The folder an eval belongs to: the one that holds it, or holds its `evals` folder."""
    holder = folder.parent
    return (holder.parent if holder.name == "evals" else holder).name


def _lead_config(reports: dict[str, Any], trials_by_config: Counter[str]) -> str | None:
    """The config the UI's Overview draws in the accent: the best pass rate among configs
    with enough graded trials to rely on, else among all. The rule is `leadOf` in the UI."""

    def graded(slug: str) -> int:
        counts = reports[slug]["counts"]
        return counts["pass"] + counts["fail"] + counts["uncertain"]

    reliable = [slug for slug in reports if graded(slug) >= _MIN_LEAD_TRIALS]
    rated = [
        slug for slug in reliable or reports if reports[slug]["suite_pass_rate"] is not None
    ]
    # `max` keeps the first of equals, so a tie on rate and trials goes by name.
    return max(
        sorted(rated),
        key=lambda slug: (round(reports[slug]["suite_pass_rate"], 9), trials_by_config[slug]),
        default=None,
    )


def _pass_rate_by_batch(
    runs: list[tuple[Path, RunRecord]], grader_name: str
) -> list[float]:
    """The pass rate of each batch these trials came from, oldest batch first."""
    batches: dict[str, dict[str, list[bool]]] = {}
    for trial_dir, run in sorted(runs, key=lambda item: item[1].started_at):
        if run.batch_id is None or run.status == "infra_error":
            continue
        grade = read_grade(trial_dir, grader_name)
        if grade is not None and grade.verdict in ("pass", "fail", "uncertain"):
            tasks = batches.setdefault(run.batch_id, {})
            tasks.setdefault(run.task, []).append(grade.verdict == "pass")
    return [
        sum(sum(passed) / len(passed) for passed in tasks.values()) / len(tasks)
        for tasks in batches.values()
    ]


def _lead_entry(
    slug: str, report: dict[str, Any], runs: list[tuple[Path, RunRecord]], grader_name: str
) -> dict[str, Any]:
    own = [(trial_dir, run) for trial_dir, run in runs if run.config_slug == slug]
    newest = max((run for _, run in own), key=lambda run: run.started_at)
    counts = report["counts"]
    return {
        "config": slug,
        "program": (newest.agent or {}).get("program"),
        "model": (newest.agent or {}).get("model") or newest.model,
        "pass_rate": report["suite_pass_rate"],
        "graded": counts["pass"] + counts["fail"] + counts["uncertain"],
        "stale_trials": counts["stale"],
        "batch_pass_rates": _pass_rate_by_batch(own, grader_name),
    }


def _trial_figures(suite: SuiteSpec, grader_name: str) -> dict[str, Any]:
    """What an eval's list entry says about its saved trials. Reads every one of them."""
    runs, _ = discover_runs(suite.runs_dir, suite.name)
    trials_by_config = Counter(run.config_slug for _, run in runs)
    reports = build_report(suite, grader_name)["configs"]
    pass_rates = {}
    failed_by_task: Counter[str] = Counter()
    graded_by_task: Counter[str] = Counter()
    for slug, report in reports.items():
        counts = report["counts"]
        pass_rates[slug] = {
            "suite_pass_rate": report["suite_pass_rate"],
            "pooled_pass_rate": report["pooled_pass_rate"],
            # The trials the rates are worked out from: an errored grade is in neither.
            "graded": counts["pass"] + counts["fail"] + counts["uncertain"],
            "trials": trials_by_config[slug],
        }
        for task, tally in report["tasks"].items():
            failed_by_task[task] += tally["fail"]
            graded_by_task[task] += tally["n"]
    worst = max(
        sorted(task for task in failed_by_task if failed_by_task[task]),
        key=lambda task: (failed_by_task[task] / graded_by_task[task], failed_by_task[task]),
        default=None,
    )
    lead = _lead_config(reports, trials_by_config)
    return {
        "trial_count": len(runs),
        "last_run_at": max((run.started_at for _, run in runs), default=None),
        "pass_rates": pass_rates,
        "lead": None if lead is None else _lead_entry(lead, reports[lead], runs, grader_name),
        "worst_task": None
        if worst is None
        else {"task": worst, "failed": failed_by_task[worst], "graded": graded_by_task[worst]},
        "tasks_failing_every_time": sum(
            1 for task, graded in graded_by_task.items() if graded and failed_by_task[task] == graded
        ),
    }


# Per eval folder and grader: what the figures were read from, and the figures.
_TrialFiguresCache = dict[tuple[Path, str], tuple[tuple[Any, ...], dict[str, Any]]]


def _eval_list_entry(
    folder: _EvalFolder, grader: str | None, figures_cache: _TrialFiguresCache
) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "path": str(folder.path),
        "project": _project_name(folder.path),
        "name": folder.name,
        "error": folder.error,
        "task_count": None,
        "trial_count": None,
        "last_run_at": None,
        "grader": None,
        "pass_rates": None,
        "lead": None,
        "worst_task": None,
        "tasks_failing_every_time": None,
    }
    if folder.error is not None:
        return entry
    try:
        suite = load_suite(folder.path)
        grader_name = grader or suite.default_grader
        grader_spec = suite.graders.get(grader_name)
        # Which trials are stale changes with the grader and the hidden tests, with no
        # trial file touched, so their hashes are part of what the figures were read from.
        hashes = (
            tuple(
                current_grader_hash(suite, grader_spec, task, {}) for task in sorted(suite.tasks)
            )
            if grader_spec is not None
            else ()
        )
        # Taken before the trials are read: a trial saved in between makes the next
        # request read them again, never keeps figures that lack it.
        fingerprint = (
            saved_trials_fingerprint(suite.runs_dir, suite.name, grader_name),
            hashes,
        )
        cached = figures_cache.get((folder.path, grader_name))
        if cached is None or cached[0] != fingerprint:
            cached = (fingerprint, _trial_figures(suite, grader_name))
            figures_cache[(folder.path, grader_name)] = cached
    except _LOAD_ERRORS as exc:
        entry["error"] = str(exc) or type(exc).__name__
        return entry
    entry["task_count"] = len(suite.tasks)
    entry["grader"] = grader_name
    entry.update(cached[1])
    return entry


def _eval_definition(suite: SuiteSpec) -> dict[str, Any]:
    """What the eval's files define, as opposed to what its saved trials show."""
    return {
        "name": suite.name,
        "description": suite.description,
        "default_config": suite.default_config,
        "default_grader": suite.default_grader,
        "configs": sorted(suite.configs),
        "tasks": [
            {
                "name": task.name,
                "prompt": task.prompt,
                "tags": list(task.tags),
                # An overlay's files enter the workspace only after the agent has exited.
                "has_hidden_tests": task.overlay is not None,
            }
            for task in suite.tasks.values()
        ],
        "graders": [
            {
                "name": grader.name,
                # In the order the grader runs them.
                "checks": [
                    {
                        "name": check.name,
                        "type": check.type,
                        "layer": check.layer,
                        "required": check.required,
                    }
                    for check in grader.checks
                ],
                "outcomes": _grader_outcomes(grader),
            }
            for grader in suite.graders.values()
        ],
    }


def _grader_outcomes(grader: GraderSpec) -> list[dict[str, Any]]:
    """The outcomes a graded verdict of this grader lists, in the same order."""
    if not grader.checks:
        return []
    declared = grader.declared_outcomes()
    observers = outcome_observers(
        [check.name for check in grader.checks], grader.outcome_of(), declared
    )
    return [
        {
            "name": name,
            "kind": declared.get(name, {}).get("kind", "wanted"),
            "unobserved": declared.get(name, {}).get("unobserved", False),
            "checks": check_names,
        }
        for name, check_names in observers.items()
    ]


class _ApiError(Exception):
    """A request the server answers with an error body instead of a result."""

    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code


def _query_time(query: dict[str, list[str]], name: str) -> datetime | None:
    raw = _query_value(query, name)
    if raw is None:
        return None
    try:
        return parse_time(raw)
    except ValueError:
        raise _ApiError(
            400, "invalid_request", f"{name!r} is not an ISO 8601 time: {raw!r}"
        ) from None


# The `code` in an error body when the handler names none. A client branches on the
# code, so these values and the ones passed explicitly must not change.
# As `MIN_TRIALS` in the UI: with fewer graded trials a config does not lead.
_MIN_LEAD_TRIALS = 3

_DEFAULT_ERROR_CODES = {
    400: "invalid_request",
    403: "forbidden",
    404: "not_found",
    413: "body_too_large",
    500: "internal_error",
}


class _SiftHTTPServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(
        self,
        server_address: tuple[str, int],
        served_paths: Sequence[Path],
        single_eval_dir: Path | None,
        grader: str | None,
        allow_remote_writes: bool,
    ) -> None:
        self.served_paths = list(served_paths)
        # Set when the server was started on exactly one eval. Only then do the routes
        # without an eval name, and the built-in page that calls them, exist. Decided once
        # at start: a route that appeared or vanished as evals came and went would break
        # an open page.
        self.single_eval_dir = single_eval_dir
        self.grader = grader
        # Lives as long as the server. Two requests at once may both read the trials and
        # both store the same figures; nothing is lost by that.
        self.trial_figures_cache: _TrialFiguresCache = {}
        super().__init__(server_address, _SiftRequestHandler)
        self.bound_to_loopback = ipaddress.ip_address(self.server_address[0]).is_loopback
        self.accepts_writes = self.bound_to_loopback or allow_remote_writes


class _SiftRequestHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        return

    def _send_bytes(
        self,
        status: int,
        content_type: str,
        payload: bytes,
        *,
        no_store: bool = False,
        etag: str | None = None,
        extra_headers: Mapping[str, str] | None = None,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        if no_store:
            self.send_header("Cache-Control", "no-store")
        if etag is not None:
            self.send_header("ETag", f'"{etag}"')
        for name, value in (extra_headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(payload)

    def _send_json(self, status: int, data: Any, *, etag: str | None = None) -> None:
        payload = json.dumps(data, indent=2, sort_keys=True).encode("utf-8")
        self._send_bytes(
            status, "application/json; charset=utf-8", payload, no_store=True, etag=etag
        )

    def _send_error_json(
        self, status: int, message: str, code: str | None = None, *, etag: str | None = None
    ) -> None:
        self._send_json(
            status, {"error": message, "code": code or _DEFAULT_ERROR_CODES[status]}, etag=etag
        )

    def _load_eval(self, eval_name: str | None) -> SuiteSpec:
        """The eval a request addresses: by name, or the one the server was started on."""
        srv = cast(_SiftHTTPServer, self.server)
        if eval_name is None:
            if srv.single_eval_dir is None:
                raise _ApiError(
                    404,
                    "not_found",
                    "This route exists only when the server is started on one eval. "
                    "List the evals at /api/evals and use /api/evals/<name>/...",
                )
            eval_dir = srv.single_eval_dir
        else:
            matches = [f for f in _find_eval_folders(srv.served_paths) if f.name == eval_name]
            if not matches:
                raise _ApiError(404, "eval_not_found", f"No eval named {eval_name!r}")
            if matches[0].error is not None:
                raise _ApiError(409, "eval_name_shared", matches[0].error)
            eval_dir = matches[0].path
        try:
            return load_suite(eval_dir)
        except _LOAD_ERRORS as exc:
            raise _ApiError(500, "eval_invalid", f"Cannot load {eval_dir}: {exc}") from exc

    def _grader_name(self, suite: SuiteSpec, query: dict[str, list[str]]) -> str:
        requested = _query_value(query, "grader")
        if requested is None:
            return cast(_SiftHTTPServer, self.server).grader or suite.default_grader
        # The name becomes part of a path under the trial's folder, so only a grader the
        # eval defines is accepted from a request.
        if requested not in suite.graders:
            raise _ApiError(400, "unknown_grader", f"Eval has no grader named {requested!r}")
        return requested

    def _refuse_foreign_request(self, *, is_write: bool) -> bool:
        """Answer 403 and return True when another website's page could have sent this request.

        Nothing else stands between a page open in the user's browser and this server: it
        has no login, and a browser sends such a page's requests to 127.0.0.1 like any other.
        """
        host = self.headers.get("Host", "")
        # A page on a domain its owner points at 127.0.0.1 is same-origin with this server
        # as far as the browser can tell, and could read every trial. Its requests still
        # carry that domain in Host.
        if cast(_SiftHTTPServer, self.server).bound_to_loopback and not _is_loopback_host(host):
            self._send_error_json(
                403,
                "Refused: the Host header does not name this machine by a loopback name",
                "foreign_host",
            )
            return True
        if not is_write:
            return False
        # Off loopback the Host check above is not made, so a page that points its own
        # domain at this address passes the Origin rule below. Nothing would stop its writes.
        if not cast(_SiftHTTPServer, self.server).accepts_writes:
            self._send_error_json(
                403,
                "Refused: this server is bound to a non-loopback address and accepts no "
                "writes. Start it with --allow-remote-writes to accept them",
                "remote_writes_off",
            )
            return True
        # A browser puts the sending page's origin on every POST, and only a page this
        # server (or a proxy in front of it) served has an origin equal to Host.
        try:
            origin = urllib.parse.urlsplit(self.headers.get("Origin", "")).netloc
        except ValueError:
            # Not a URL at all, such as `http://[bad`.
            origin = ""
        if not origin or origin.lower() != host.lower():
            self._send_error_json(
                403,
                "Refused: a write needs an Origin header that matches the Host header",
                "foreign_origin",
            )
            return True
        return False

    def do_GET(self) -> None:
        if not self._refuse_foreign_request(is_write=False):
            self._answer("GET")

    def do_POST(self) -> None:
        if not self._refuse_foreign_request(is_write=True):
            self._answer("POST")

    def do_PUT(self) -> None:
        if not self._refuse_foreign_request(is_write=True):
            self._answer("PUT")

    def _answer(self, method: str) -> None:
        try:
            parsed = urllib.parse.urlsplit(self.path)
            if not parsed.path.startswith("/"):
                raise _ApiError(404, "not_found", "Not found")
            query = urllib.parse.parse_qs(parsed.query, keep_blank_values=False)
            # Split before unquoting, so an encoded slash stays inside its segment.
            segments = [urllib.parse.unquote(s) for s in parsed.path.split("/")[1:]]
            self._route(method, segments, query)
        except _ApiError as exc:
            self._send_error_json(exc.status, str(exc), exc.code)
        except Exception as exc:  # noqa: BLE001
            # Whatever a handler raised, the client gets an answer and the server lives on.
            self._send_error_json(500, f"Internal server error: {exc}")

    def _send_ui_file(self, ui_dir: Path, segments: list[str]) -> None:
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
        self._send_bytes(
            200, content_type, file.read_bytes(), no_store=is_index, extra_headers=headers
        )

    def _route(self, method: str, segments: list[str], query: dict[str, list[str]]) -> None:
        if method == "GET" and segments[0] != "api":
            ui_dir = _packaged_ui_dir()
            if (ui_dir / "index.html").is_file():
                self._send_ui_file(ui_dir, segments)
                return
        if method == "GET" and segments == [""]:
            suite = self._load_eval(None)
            body = _render_dashboard_html(suite.name).encode("utf-8")
            self._send_bytes(200, "text/html; charset=utf-8", body, no_store=True)
            return
        if segments[0] != "api":
            raise _ApiError(404, "not_found", "Not found")
        if method == "GET" and segments == ["api", "evals"]:
            srv = cast(_SiftHTTPServer, self.server)
            entries = [
                _eval_list_entry(folder, srv.grader, srv.trial_figures_cache)
                for folder in _find_eval_folders(srv.served_paths)
            ]
            self._send_json(200, {"evals": entries})
            return
        if method in ("GET", "PUT") and segments == ["api", "preferences"]:
            try:
                folder = user_config_dir()
            except RuntimeError as exc:
                raise _ApiError(500, "no_home_folder", str(exc)) from exc
            self._handle_document(method, folder / SETTINGS_FILE_NAME)
            return

        # /api/evals/<name>/<route> addresses an eval by name; /api/<route> addresses the
        # one eval the server was started on.
        if segments[1:2] == ["evals"] and len(segments) > 2:
            eval_name, route = segments[2], segments[3:]
        else:
            eval_name, route = None, segments[1:]

        # Each branch loads the eval itself, so an unknown route is a 404 whatever state
        # the eval is in, and only the routes that read grades look at `?grader=`.
        match (method, route):
            case ("GET" | "PUT", ["settings"]):
                suite = self._load_eval(eval_name)
                self._handle_document(method, suite.root_dir / SETTINGS_FILE_NAME)
            case ("GET", ["definition"]):
                self._send_json(200, _eval_definition(self._load_eval(eval_name)))
            case ("GET", ["summary"]):
                suite = self._load_eval(eval_name)
                self._handle_summary(suite, self._grader_name(suite, query), query)
            case ("GET", ["trials"]):
                suite = self._load_eval(eval_name)
                # The named route wraps the list so that fields can be added beside it.
                self._handle_trials(
                    suite, self._grader_name(suite, query), query, wrapped=eval_name is not None
                )
            case ("GET", ["undecided"] | ["undecided", "grades"]):
                suite = self._load_eval(eval_name)
                grader_name = self._grader_name(suite, query)
                self._handle_undecided(
                    suite, grader_name, query, with_verdicts=route[-1] == "grades"
                )
            case ("GET", ["undecided", "evidence"]):
                suite = self._load_eval(eval_name)
                self._handle_evidence(suite, self._grader_name(suite, query), query)
            case ("GET", ["trial", task, config_slug, trial_id]):
                suite = self._load_eval(eval_name)
                grader_name = self._grader_name(suite, query)
                self._handle_trial_detail(suite, grader_name, task, config_slug, trial_id)
            case ("GET", ["decisions"]):
                suite = self._load_eval(eval_name)
                self._handle_decisions(suite, self._grader_name(suite, query))
            case ("POST", ["decisions"]):
                suite = self._load_eval(eval_name)
                self._handle_save_decision(suite, self._grader_name(suite, query))
            case ("POST", ["decisions", "coverage"]):
                suite = self._load_eval(eval_name)
                self._handle_decision_coverage(suite, self._grader_name(suite, query))
            case ("POST", ["decisions", "remove"]):
                suite = self._load_eval(eval_name)
                self._handle_remove_decision(suite, self._grader_name(suite, query))
            case ("POST", ["trial", task, config_slug, trial_id, "annotate"]):
                self._handle_annotate(self._load_eval(eval_name), task, config_slug, trial_id)
            case (_, ["trial", *rest]) if "." in rest or ".." in rest:
                raise _ApiError(400, "invalid_request", "Invalid trial path")
            case _:
                raise _ApiError(404, "not_found", "Not found")

    def _handle_summary(
        self, suite: SuiteSpec, grader_name: str, query: dict[str, list[str]]
    ) -> None:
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
        payload = {
            **report,
            "suite": suite.name,
            "grader": grader_name,
            "tasks": sorted(task_names),
            "configs": report["configs"],
        }
        self._send_json(200, payload)

    def _handle_undecided(
        self,
        suite: SuiteSpec,
        grader_name: str,
        query: dict[str, list[str]],
        *,
        with_verdicts: bool,
    ) -> None:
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
        self._send_json(200, report)

    def _handle_evidence(
        self, suite: SuiteSpec, grader_name: str, query: dict[str, list[str]]
    ) -> None:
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
        self._send_json(200, evidence)

    def _handle_trials(
        self, suite: SuiteSpec, grader_name: str, query: dict[str, list[str]], *, wrapped: bool
    ) -> None:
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
        self._send_json(200, {"trials": items} if wrapped else items)

    def _parse_trial_segments(
        self, raw_task: str, raw_cfg: str, raw_tid: str
    ) -> tuple[str, str, str] | None:
        try:
            return _validate_trial_segments(raw_task, raw_cfg, raw_tid)
        except ValueError as exc:
            self._send_error_json(400, str(exc))
            return None

    def _trial_dir_or_error(
        self, suite: SuiteSpec, segments: tuple[str, str, str]
    ) -> Path | None:
        try:
            return _resolve_trial_dir(suite.runs_dir, suite.name, *segments)
        except ValueError as exc:
            self._send_error_json(400, str(exc))
            return None

    def _handle_trial_detail(
        self, suite: SuiteSpec, grader_name: str, raw_task: str, raw_cfg: str, raw_tid: str
    ) -> None:
        segments = self._parse_trial_segments(raw_task, raw_cfg, raw_tid)
        if segments is None:
            return

        trial_dir = self._trial_dir_or_error(suite, segments)
        if trial_dir is None:
            return

        run_json = trial_dir / "run.json"
        if not run_json.is_file():
            self._send_error_json(404, "Trial not found", "trial_not_found")
            return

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
        payload = {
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
        self._send_json(200, payload)

    def _read_json_object(self) -> dict[str, Any]:
        """The request's body as a JSON object. Raises _ApiError for any other body."""
        try:
            content_length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            content_length = -1
        if content_length < 0:
            raise _ApiError(400, "invalid_request", "Missing or invalid Content-Length header")
        if content_length > _MAX_BODY_BYTES:
            raise _ApiError(413, "body_too_large", "Request body exceeds 64KB limit")
        try:
            data = json.loads(self.rfile.read(content_length).decode("utf-8"))
        # ValueError also covers a number with more digits than Python will convert.
        except (ValueError, RecursionError) as exc:
            raise _ApiError(400, "invalid_request", f"Malformed JSON body: {exc}") from exc
        if not isinstance(data, dict):
            raise _ApiError(400, "invalid_request", "Expected JSON object body")
        return data

    def _handle_document(self, method: str, path: Path) -> None:
        """GET or PUT of one `ui.json`. A PUT replaces only the version its If-Match names."""
        try:
            if method == "GET":
                payload = read_document(path)
                self._send_bytes(
                    200,
                    "application/json; charset=utf-8",
                    payload,
                    no_store=True,
                    etag=document_tag(payload),
                )
                return
            # The body is read before any refusal: closing on unread bytes resets the
            # connection and the client never sees the answer.
            document = self._read_json_object()
            if_match = self.headers.get("If-Match")
            if if_match is None:
                raise _ApiError(
                    428, "precondition_required", "A write needs If-Match with the ETag last read"
                )
            try:
                payload = encode_document(document)
            except ValueError as exc:
                raise _ApiError(400, "invalid_request", f"Cannot store the body: {exc}") from exc
            replace_document(path, payload, if_match.strip().strip('"'))
        except SettingsUnreadableError as exc:
            raise _ApiError(500, "settings_unreadable", str(exc)) from exc
        except SettingsChangedError as exc:
            self._send_error_json(412, str(exc), "settings_changed", etag=exc.current_tag)
            return
        self._send_json(200, {"saved": True}, etag=document_tag(payload))

    def _handle_decisions(self, suite: SuiteSpec, grader_name: str) -> None:
        try:
            decisions, stale = load_decisions(suite, grader_name)
        except DecisionsFileError as exc:
            raise _ApiError(500, "decisions_invalid", str(exc)) from exc
        entries = [
            {**described_decision(decision), "stale": is_stale}
            for found, is_stale in ((decisions, False), (stale, True))
            for decision in found
        ]
        self._send_json(
            200,
            {
                "grader": grader_name,
                "decisions_file": str(decisions_path(suite, grader_name)),
                "saved_decisions_file": str(saved_decisions_path(suite, grader_name)),
                "decisions": sorted(entries, key=lambda entry: entry["behaviour"]),
            },
        )

    def _decision_in_body(self, suite: SuiteSpec, grader_name: str) -> Decision:
        try:
            return parse_decision(suite, grader_name, self._read_json_object())
        except DecisionRefusedError as exc:
            raise _ApiError(400, "invalid_request", str(exc)) from exc

    def _handle_save_decision(self, suite: SuiteSpec, grader_name: str) -> None:
        decision = self._decision_in_body(suite, grader_name)
        try:
            saved = save_decision(suite, grader_name, decision)
        except DecisionsFileError as exc:
            raise _ApiError(500, "decisions_invalid", str(exc)) from exc
        self._send_json(200, decision_entry(saved))

    def _handle_decision_coverage(self, suite: SuiteSpec, grader_name: str) -> None:
        """What saving the decision in the body would take off the undecided list. Saves nothing."""
        decision = self._decision_in_body(suite, grader_name)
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
        self._send_json(200, {"covered": covered})

    def _handle_remove_decision(self, suite: SuiteSpec, grader_name: str) -> None:
        data = self._read_json_object()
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
            removed = remove_saved_decision(
                suite, grader_name, behaviour, match=match, tasks=tasks
            )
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
        self._send_json(200, {"removed": True})

    def _handle_annotate(
        self, suite: SuiteSpec, raw_task: str, raw_cfg: str, raw_tid: str
    ) -> None:
        segments = self._parse_trial_segments(raw_task, raw_cfg, raw_tid)
        if segments is None:
            return

        data = self._read_json_object()

        trial_dir = self._trial_dir_or_error(suite, segments)
        if trial_dir is None:
            return

        if not (trial_dir / "run.json").is_file():
            self._send_error_json(404, "Trial not found", "trial_not_found")
            return

        reviewer_raw = data.get("reviewer")
        if not isinstance(reviewer_raw, str):
            self._send_error_json(400, "Field 'reviewer' must be a string")
            return
        try:
            reviewer = _validate_name(reviewer_raw, "reviewer")
        except ValueError as exc:
            self._send_error_json(400, str(exc))
            return

        verdict = data.get("verdict")
        if not isinstance(verdict, str) or verdict not in VALID_HUMAN_VERDICTS:
            self._send_error_json(
                400, "Field 'verdict' must be one of: pass, fail, uncertain"
            )
            return

        notes = data.get("notes", "")
        if notes is None:
            notes = ""
        if not isinstance(notes, str):
            self._send_error_json(400, "Field 'notes' must be a string")
            return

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
                    self._send_error_json(400, "Invalid reviewer path")
                    return
                atomic_write_json(target, annotation)
        except BlockingIOError:
            self._send_error_json(
                409,
                "This trial is being graded. Save the review again once the grading is done.",
                "trial_being_graded",
            )
            return
        self._send_json(200, annotation)


def create_server(
    paths: Sequence[Path],
    *,
    host: str = "127.0.0.1",
    port: int = 8765,
    grader: str | None = None,
    allow_remote_writes: bool = False,
) -> ThreadingHTTPServer:
    """A server for the evals under `paths`: each an eval, or a folder whose children are evals.

    A packaged web UI is served whatever is found. Started on exactly one eval, it also
    serves the routes without an eval name, and the built-in page where there is no
    packaged UI, and that eval must load. Otherwise it starts with whatever it finds,
    which may be nothing.

    Bound to a non-loopback `host`, it refuses every write unless `allow_remote_writes`.
    """
    # A path given twice is one path, and so still counts as "started on one eval".
    served_paths = list(dict.fromkeys(Path(path).resolve() for path in paths))
    for served in served_paths:
        if not served.is_dir():
            raise FileNotFoundError(f"Not a folder: {served}")
    single_eval_dir = None
    if len(served_paths) == 1 and (served_paths[0] / "eval.toml").is_file():
        single_eval_dir = served_paths[0]
        load_suite(single_eval_dir)
    return _SiftHTTPServer(
        (host, port), served_paths, single_eval_dir, grader, allow_remote_writes
    )


def serve_paths(
    paths: Sequence[Path],
    *,
    host: str = "127.0.0.1",
    port: int = 8765,
    grader: str | None = None,
    allow_remote_writes: bool = False,
) -> int:
    server = cast(
        _SiftHTTPServer,
        create_server(
            paths, host=host, port=port, grader=grader, allow_remote_writes=allow_remote_writes
        ),
    )
    bound_host, bound_port = server.server_address[:2]
    print(f"sift serve listening on http://{bound_host}:{bound_port}/", flush=True)
    if not server.accepts_writes:
        print(
            f"Bound to {bound_host}, not a loopback address: reviews, decisions and UI settings "
            "cannot be saved. "
            "Pass --allow-remote-writes to accept writes from anyone who can reach the port.",
            flush=True,
        )
    if server.single_eval_dir is None and not (_packaged_ui_dir() / "index.html").is_file():
        print(
            "Serving a folder of evals: they are listed at /api/evals. "
            "The built-in page needs one eval: sift serve <eval>",
            flush=True,
        )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


def _render_dashboard_html(suite_name: str) -> str:
    return _DASHBOARD_TEMPLATE.replace("__SUITE_NAME__", html.escape(suite_name))


_DARK_THEME_VARS = """    --bg: #0f141c;
    --surface: #161d27;
    --surface-alt: #1d2633;
    --border: #2b3648;
    --text: #e6edf3;
    --muted: #8b98a9;
    --accent: #60a5fa;
    --accent-soft: #1e3a5f;
    --pass-bg: #123824;
    --pass-fg: #6ee7b7;
    --fail-bg: #45181c;
    --fail-fg: #fca5a5;
    --uncertain-bg: #422c0c;
    --uncertain-fg: #fcd34d;
    --error-bg: #321847;
    --error-fg: #d8b4fe;
    --ungraded-bg: #26303f;
    --ungraded-fg: #cbd5e1;
    --diff-add-bg: #122e1f;
    --diff-add-fg: #7ee787;
    --diff-del-bg: #3a171b;
    --diff-del-fg: #ffa198;
    --diff-hunk-bg: #162b45;
    --diff-hunk-fg: #79c0ff;
"""


_DASHBOARD_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>sift — __SUITE_NAME__</title>
<style>
  :root {
    --bg: #f7f8fa;
    --surface: #ffffff;
    --surface-alt: #f0f2f6;
    --border: #d8dde6;
    --text: #1b2230;
    --muted: #5a6578;
    --accent: #2563eb;
    --accent-soft: #dbeafe;
    --pass-bg: #dcfce7;
    --pass-fg: #166534;
    --fail-bg: #fee2e2;
    --fail-fg: #991b1b;
    --uncertain-bg: #fef3c7;
    --uncertain-fg: #92400e;
    --error-bg: #f3e8ff;
    --error-fg: #6b21a8;
    --ungraded-bg: #e5e7eb;
    --ungraded-fg: #374151;
    --diff-add-bg: #e6ffec;
    --diff-add-fg: #116329;
    --diff-del-bg: #ffebe9;
    --diff-del-fg: #82071e;
    --diff-hunk-bg: #ddf4ff;
    --diff-hunk-fg: #0550ae;
  }
  @media (prefers-color-scheme: dark) {
    :root:not([data-theme="light"]) {
__DARK_THEME_VARS__
    }
  }
  :root[data-theme="dark"] {
__DARK_THEME_VARS__
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    font-size: 14px;
    line-height: 1.45;
    background: var(--bg);
    color: var(--text);
  }
  header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    padding: 12px 20px;
    background: var(--surface);
    border-bottom: 1px solid var(--border);
  }
  header h1 {
    margin: 0;
    font-size: 17px;
    font-weight: 600;
  }
  .meta-line {
    color: var(--muted);
    font-size: 13px;
  }
  main {
    padding: 16px 20px 32px;
    max-width: 1600px;
    margin: 0 auto;
    display: flex;
    flex-direction: column;
    gap: 16px;
  }
  .card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 14px 16px;
  }
  .card h2 {
    margin: 0 0 10px;
    font-size: 14px;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    color: var(--muted);
  }
  .filters {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 10px;
  }
  label.inline {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    font-size: 13px;
    color: var(--muted);
  }
  select, input, textarea, button {
    font: inherit;
    color: var(--text);
    background: var(--surface-alt);
    border: 1px solid var(--border);
    border-radius: 6px;
    padding: 5px 9px;
  }
  button {
    cursor: pointer;
    font-weight: 500;
  }
  button:hover {
    border-color: var(--accent);
  }
  button.active {
    background: var(--accent-soft);
    border-color: var(--accent);
  }
  button.primary {
    background: var(--accent);
    color: #fff;
    border-color: var(--accent);
  }
  table {
    width: 100%;
    border-collapse: collapse;
    font-size: 13px;
  }
  th, td {
    text-align: left;
    padding: 7px 10px;
    border-bottom: 1px solid var(--border);
    vertical-align: middle;
  }
  th {
    color: var(--muted);
    font-weight: 600;
    white-space: nowrap;
  }
  tbody tr.clickable { cursor: pointer; }
  tbody tr.clickable:hover { background: var(--surface-alt); }
  tbody tr.selected { background: var(--accent-soft); }
  .num { text-align: right; font-variant-numeric: tabular-nums; }
  .mono {
    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    font-size: 12px;
  }
  .badge {
    display: inline-block;
    padding: 2px 7px;
    border-radius: 999px;
    font-size: 11px;
    font-weight: 600;
    text-transform: uppercase;
  }
  .v-pass { background: var(--pass-bg); color: var(--pass-fg); }
  .v-fail { background: var(--fail-bg); color: var(--fail-fg); }
  .v-uncertain { background: var(--uncertain-bg); color: var(--uncertain-fg); }
  .v-error { background: var(--error-bg); color: var(--error-fg); }
  .v-ungraded, .v-skipped { background: var(--ungraded-bg); color: var(--ungraded-fg); }
  .workspace {
    display: grid;
    grid-template-columns: minmax(420px, 1fr) minmax(460px, 1.25fr);
    gap: 16px;
    align-items: start;
  }
  @media (max-width: 1050px) {
    .workspace { grid-template-columns: 1fr; }
  }
  .table-wrap {
    overflow-x: auto;
    max-height: 72vh;
    overflow-y: auto;
  }
  .detail-section {
    margin-top: 14px;
    padding-top: 12px;
    border-top: 1px solid var(--border);
  }
  .detail-section h3 {
    margin: 0 0 8px;
    font-size: 13px;
    font-weight: 600;
    color: var(--muted);
    text-transform: uppercase;
    letter-spacing: 0.03em;
  }
  .kv-grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(170px, 1fr));
    gap: 8px;
  }
  .kv {
    background: var(--surface-alt);
    border-radius: 6px;
    padding: 6px 8px;
  }
  .kv .k { font-size: 11px; color: var(--muted); }
  .kv .v { font-size: 13px; font-weight: 500; word-break: break-word; }
  .check-card {
    border: 1px solid var(--border);
    border-radius: 6px;
    padding: 9px 10px;
    margin-bottom: 8px;
    background: var(--surface-alt);
  }
  .check-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
  }
  .prob-list { margin-top: 8px; display: flex; flex-direction: column; gap: 5px; }
  .prob-row {
    display: grid;
    grid-template-columns: minmax(110px, 160px) 1fr 48px;
    align-items: center;
    gap: 8px;
    font-size: 12px;
  }
  .prob-track {
    height: 8px;
    border-radius: 999px;
    background: var(--border);
    overflow: hidden;
  }
  .prob-fill {
    height: 100%;
    background: var(--accent);
    border-radius: 999px;
  }
  .prob-fill.high { background: var(--pass-fg); }
  .prob-fill.mid { background: var(--uncertain-fg); }
  .prob-fill.low { background: var(--fail-fg); }
  pre.code-box {
    margin: 0;
    padding: 10px;
    border-radius: 6px;
    background: var(--surface-alt);
    border: 1px solid var(--border);
    overflow-x: auto;
    max-height: 320px;
    overflow-y: auto;
    white-space: pre-wrap;
    word-break: break-word;
  }
  .diff-box {
    border: 1px solid var(--border);
    border-radius: 6px;
    overflow: auto;
    max-height: 340px;
    background: var(--surface-alt);
    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    font-size: 12px;
    line-height: 1.4;
  }
  .diff-line {
    padding: 0 10px;
    white-space: pre;
    min-width: max-content;
  }
  .diff-add { background: var(--diff-add-bg); color: var(--diff-add-fg); }
  .diff-del { background: var(--diff-del-bg); color: var(--diff-del-fg); }
  .diff-hunk { background: var(--diff-hunk-bg); color: var(--diff-hunk-fg); font-weight: 600; }
  .diff-hdr { color: var(--muted); font-weight: 600; }
  .trace-item {
    border-left: 3px solid var(--border);
    padding: 5px 10px;
    margin-bottom: 6px;
    background: var(--surface-alt);
    border-radius: 0 6px 6px 0;
    font-size: 12px;
  }
  .trace-item.err { border-left-color: var(--fail-fg); }
  .trace-item.tool { border-left-color: var(--accent); }
  .annot-item {
    border: 1px solid var(--border);
    border-radius: 6px;
    padding: 8px 10px;
    margin-bottom: 8px;
    background: var(--surface-alt);
  }
  .annot-form {
    display: flex;
    flex-direction: column;
    gap: 8px;
  }
  .annot-row {
    display: flex;
    gap: 8px;
    flex-wrap: wrap;
  }
  .annot-row input { flex: 1; min-width: 140px; }
  .muted { color: var(--muted); }
</style>
</head>
<body>
<header>
  <div>
    <h1 id="suite-title">sift — __SUITE_NAME__</h1>
    <div id="suite-meta" class="meta-line">Loading suite summary...</div>
  </div>
  <div class="filters">
    <button id="btn-refresh" type="button">Refresh</button>
    <button id="btn-theme" type="button">Theme</button>
  </div>
</header>
<main>
  <section class="card">
    <h2>Suite Summary</h2>
    <div class="table-wrap">
      <table>
        <thead>
          <tr>
            <th>Config</th>
            <th class="num">Suite Pass</th>
            <th class="num">Pooled</th>
            <th class="num" id="th-passk">pass@1</th>
            <th class="num">P/F/U/E</th>
            <th class="num">CPST</th>
            <th class="num">p50ms</th>
          </tr>
        </thead>
        <tbody id="summary-body">
          <tr><td colspan="7" class="muted">Loading...</td></tr>
        </tbody>
      </table>
    </div>
  </section>

  <section class="card filters">
    <label class="inline">Task
      <select id="filter-task"><option value="">All tasks</option></select>
    </label>
    <label class="inline">Config
      <select id="filter-config"><option value="">All configs</option></select>
    </label>
    <label class="inline">Verdict
      <select id="filter-verdict">
        <option value="">All verdicts</option>
        <option value="pass">pass</option>
        <option value="fail">fail</option>
        <option value="uncertain">uncertain</option>
        <option value="error">error</option>
        <option value="ungraded">ungraded</option>
      </select>
    </label>
    <button id="btn-uncertain" type="button">Uncertain Queue</button>
    <label class="inline">
      <input id="toggle-autorefresh" type="checkbox"> Auto-refresh (3s)
    </label>
  </section>

  <div class="workspace">
    <section class="card">
      <h2 id="trials-heading">Trials</h2>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Task</th>
              <th>Config</th>
              <th>Trial ID</th>
              <th>Status</th>
              <th>Verdict</th>
              <th class="num">Duration</th>
              <th class="num">Cost</th>
            </tr>
          </thead>
          <tbody id="trials-body">
            <tr><td colspan="7" class="muted">Loading...</td></tr>
          </tbody>
        </table>
      </div>
    </section>

    <section class="card" id="detail-pane">
      <h2>Trial Detail</h2>
      <p class="muted">Select a trial from the table to inspect checks, diff, trace, output, and annotations.</p>
    </section>
  </div>
</main>
<script>
(() => {
  const state = {
    selected: null,
    timer: null,
    summary: null,
  };

  const el = (id) => document.getElementById(id);

  function esc(val) {
    return String(val ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function fmtPct(v) {
    return typeof v === "number" ? (v * 100).toFixed(1) + "%" : "N/A";
  }

  function fmtCost(v) {
    return typeof v === "number" ? "$" + v.toFixed(4) : "N/A";
  }

  function fmtMs(v) {
    return typeof v === "number" ? Math.round(v) + " ms" : "N/A";
  }

  function badge(verdict) {
    const v = verdict || "ungraded";
    return '<span class="badge v-' + esc(v) + '">' + esc(v) + '</span>';
  }

  function syncSelectOptions(selectEl, values, placeholder) {
    const prev = selectEl.value;
    selectEl.innerHTML = '<option value="">' + esc(placeholder) + '</option>' +
      values.map((v) => '<option value="' + esc(v) + '">' + esc(v) + '</option>').join("");
    if (values.includes(prev)) selectEl.value = prev;
  }

  function renderSummary(summary) {
    state.summary = summary;
    const k = summary.k ?? 1;
    el("suite-title").textContent = "sift — " + summary.suite;
    const warnParts = [];
    if (summary.incomplete_dirs) warnParts.push(summary.incomplete_dirs + " incomplete");
    if ((summary.stale_trials || []).length) warnParts.push(summary.stale_trials.length + " stale");
    el("suite-meta").textContent =
      "Grader: " + summary.grader +
      " | Uncertain: " + (summary.uncertain_trials || []).length +
      (warnParts.length ? " | Warnings: " + warnParts.join(", ") : "");
    el("th-passk").textContent = "pass@" + k;

    const configs = summary.configs || {};
    const slugs = Object.keys(configs);
    syncSelectOptions(el("filter-task"), summary.tasks || [], "All tasks");
    syncSelectOptions(el("filter-config"), slugs, "All configs");

    const tbody = el("summary-body");
    if (!slugs.length) {
      tbody.innerHTML = '<tr><td colspan="7" class="muted">No runs discovered yet.</td></tr>';
      return;
    }
    tbody.innerHTML = slugs.map((slug) => {
      const c = configs[slug];
      const ct = c.counts || {};
      const pfue = [ct.pass || 0, ct.fail || 0, ct.uncertain || 0, ct.error || 0].join("/");
      return "<tr>" +
        '<td class="mono">' + esc(slug) + "</td>" +
        '<td class="num">' + esc(fmtPct(c.suite_pass_rate)) + "</td>" +
        '<td class="num">' + esc(fmtPct(c.pooled_pass_rate)) + "</td>" +
        '<td class="num">' + esc(fmtPct(c["pass@" + k])) + "</td>" +
        '<td class="num mono">' + esc(pfue) + "</td>" +
        '<td class="num">' + esc(fmtCost(c.cpst_usd)) + "</td>" +
        '<td class="num">' + esc(typeof c.duration_p50_ms === "number" ? Math.round(c.duration_p50_ms) : "N/A") + "</td>" +
        "</tr>";
    }).join("");
  }

  function renderTrials(trials) {
    el("trials-heading").textContent = "Trials (" + trials.length + ")";
    const tbody = el("trials-body");
    if (!trials.length) {
      tbody.innerHTML = '<tr><td colspan="7" class="muted">No trials match the current filters.</td></tr>';
      return;
    }
    tbody.innerHTML = trials.map((t) => {
      const sel = state.selected &&
        state.selected.task === t.task &&
        state.selected.config_slug === t.config_slug &&
        state.selected.trial_id === t.trial_id;
      const annotNote = t.human_annotations_count > 0
        ? ' <span class="muted">(' + t.human_annotations_count + 'h)</span>' : "";
      return '<tr class="clickable' + (sel ? " selected" : "") + '"' +
        ' data-task="' + esc(t.task) + '"' +
        ' data-config="' + esc(t.config_slug) + '"' +
        ' data-tid="' + esc(t.trial_id) + '">' +
        '<td class="mono">' + esc(t.task) + "</td>" +
        '<td class="mono">' + esc(t.config_slug) + "</td>" +
        '<td class="mono">' + esc(t.trial_id) + "</td>" +
        '<td class="mono">' + esc(t.status) + "</td>" +
        "<td>" + badge(t.verdict) + annotNote + "</td>" +
        '<td class="num">' + esc(fmtMs(t.duration_ms)) + "</td>" +
        '<td class="num">' + esc(fmtCost(t.cost_usd)) + "</td>" +
        "</tr>";
    }).join("");

    tbody.querySelectorAll("tr.clickable").forEach((row) => {
      row.addEventListener("click", () => {
        state.selected = {
          task: row.dataset.task,
          config_slug: row.dataset.config,
          trial_id: row.dataset.tid,
        };
        tbody.querySelectorAll("tr").forEach((r) => r.classList.remove("selected"));
        row.classList.add("selected");
        loadTrialDetail(state.selected);
      });
    });
  }

  function probBarHtml(label, value) {
    if (typeof value !== "number" || Number.isNaN(value)) return "";
    const clamped = Math.max(0, Math.min(1, value));
    const pct = (clamped * 100).toFixed(1) + "%";
    const tone = clamped >= 0.8 ? "high" : clamped <= 0.2 ? "low" : "mid";
    return '<div class="prob-row">' +
      '<span class="mono" title="' + esc(label) + '">' + esc(label) + "</span>" +
      '<div class="prob-track"><div class="prob-fill ' + tone + '" style="width:' + pct + '"></div></div>' +
      '<span class="num mono">' + esc(pct) + "</span>" +
      "</div>";
  }

  function renderCheckProbabilities(chk) {
    const rows = [];
    const details = chk.details || {};
    if (typeof details.probability === "number") rows.push(probBarHtml("probability", details.probability));
    if (typeof details.confidence === "number") rows.push(probBarHtml("confidence", details.confidence));
    if (details.probabilities && typeof details.probabilities === "object") {
      for (const [k, v] of Object.entries(details.probabilities)) {
        rows.push(probBarHtml(k, v));
      }
    }
    if (details.questions && typeof details.questions === "object") {
      for (const [qKey, qVal] of Object.entries(details.questions)) {
        if (!qVal || typeof qVal !== "object") continue;
        if (typeof qVal.probability === "number") {
          rows.push(probBarHtml(qKey + " (p)", qVal.probability));
        }
        if (typeof qVal.confidence === "number") {
          rows.push(probBarHtml(qKey + " (conf)", qVal.confidence));
        }
        const rawProbs = qVal.probabilities || (qVal.raw && qVal.raw.probabilities);
        if (rawProbs && typeof rawProbs === "object") {
          for (const [pk, pv] of Object.entries(rawProbs)) {
            rows.push(probBarHtml(qKey + ":" + pk, pv));
          }
        }
      }
    }
    const filtered = rows.filter(Boolean);
    return filtered.length ? '<div class="prob-list">' + filtered.join("") + "</div>" : "";
  }

  function renderDiff(diffText) {
    if (!diffText) return '<div class="muted">No diff captured.</div>';
    const lines = diffText.split(/\r?\n/);
    return '<div class="diff-box">' + lines.map((line) => {
      let cls = "";
      if (line.startsWith("@@")) cls = "diff-hunk";
      else if (line.startsWith("+++") || line.startsWith("---") || line.startsWith("diff ")) cls = "diff-hdr";
      else if (line.startsWith("+")) cls = "diff-add";
      else if (line.startsWith("-")) cls = "diff-del";
      return '<div class="diff-line ' + cls + '">' + esc(line || " ") + "</div>";
    }).join("") + "</div>";
  }

  function renderTrace(events) {
    if (!events || !events.length) return '<div class="muted">No steps recorded.</div>';
    return events.map((ev, idx) => {
      const t = ev.type || "event";
      const cls = ev.is_error ? "err" : (t === "tool_call" || t === "tool_result" ? "tool" : "");
      let body = "";
      if (t === "message") {
        body = "<strong>" + esc(ev.role || "message") + "</strong>: " + esc(typeof ev.content === "string" ? ev.content : JSON.stringify(ev.content));
      } else if (t === "tool_call") {
        body = "<strong>tool_call</strong> " + esc(ev.name) + "(" + esc(JSON.stringify(ev.args || {})) + ")";
      } else if (t === "tool_result") {
        const ms = typeof ev.ms === "number" ? " (" + ev.ms + "ms)" : "";
        const errTag = ev.is_error ? ' <span class="badge v-fail">error</span>' : "";
        body = "<strong>tool_result</strong> " + esc(ev.name) + esc(ms) + errTag + ": " + esc(typeof ev.output === "string" ? ev.output : JSON.stringify(ev.output));
      } else if (t === "usage") {
        body = "<strong>usage</strong> " + esc(ev.model || "") + " in=" + esc(ev.input_tokens ?? 0) + " out=" + esc(ev.output_tokens ?? 0) + (typeof ev.cost_usd === "number" ? " " + fmtCost(ev.cost_usd) : "");
      } else {
        body = esc(JSON.stringify(ev));
      }
      return '<div class="trace-item ' + cls + ' mono"><span class="muted">#' + (idx + 1) + "</span> " + body + "</div>";
    }).join("");
  }

  function renderTrialDetail(detail) {
    const pane = el("detail-pane");
    const run = detail.run;
    const grade = detail.grade;
    const cost = run.usage && typeof run.usage.cost_usd === "number" ? fmtCost(run.usage.cost_usd) : "N/A";

    const checksHtml = grade && grade.checks && grade.checks.length
      ? grade.checks.map((chk) => {
          const score = typeof chk.score === "number" ? "score=" + chk.score.toFixed(2) : "";
          return '<div class="check-card">' +
            '<div class="check-head">' +
              '<div><strong class="mono">' + esc(chk.name) + '</strong> <span class="muted">(' + esc(chk.type) + " / " + esc(chk.layer) + ")</span></div>" +
              "<div>" + (score ? '<span class="mono muted" style="margin-right:6px">' + esc(score) + "</span>" : "") + badge(chk.verdict) + (chk.counted === false ? ' <span class="muted">(not counted)</span>' : "") + "</div>" +
            "</div>" +
            (chk.notes ? '<div class="muted" style="margin-top:4px">' + esc(chk.notes) + "</div>" : "") +
            renderCheckProbabilities(chk) +
            "</div>";
        }).join("")
      : '<div class="muted">No checks recorded for this grader.</div>';

    const annots = detail.human_annotations || {};
    const annotKeys = Object.keys(annots);
    const annotsHtml = annotKeys.length
      ? annotKeys.map((k) => {
          const a = annots[k];
          return '<div class="annot-item">' +
            '<div class="check-head"><strong>' + esc(a.reviewer || k) + "</strong><div>" + badge(a.verdict) + ' <span class="muted mono">' + esc(a.annotated_at || "") + "</span></div></div>" +
            (a.notes ? '<div style="margin-top:4px">' + esc(a.notes) + "</div>" : "") +
            "</div>";
        }).join("")
      : '<div class="muted" style="margin-bottom:8px">No human annotations yet.</div>';

    pane.innerHTML =
      "<h2>Trial Detail</h2>" +
      '<div class="kv-grid">' +
        '<div class="kv"><div class="k">Task</div><div class="v mono">' + esc(run.task) + "</div></div>" +
        '<div class="kv"><div class="k">Config</div><div class="v mono">' + esc(run.config_slug) + "</div></div>" +
        '<div class="kv"><div class="k">Trial ID</div><div class="v mono">' + esc(run.trial_id) + "</div></div>" +
        '<div class="kv"><div class="k">Status</div><div class="v mono">' + esc(run.status) + "</div></div>" +
        '<div class="kv"><div class="k">Verdict</div><div class="v">' + badge(grade ? grade.verdict : "ungraded") + "</div></div>" +
        '<div class="kv"><div class="k">Duration</div><div class="v">' + esc(fmtMs(run.duration_ms)) + "</div></div>" +
        '<div class="kv"><div class="k">Cost</div><div class="v">' + esc(cost) + "</div></div>" +
        '<div class="kv"><div class="k">Model</div><div class="v mono">' + esc(run.model || "N/A") + "</div></div>" +
        '<div class="kv"><div class="k">Started</div><div class="v mono">' + esc(run.started_at) + "</div></div>" +
      "</div>" +
      (run.error ? '<div class="detail-section"><h3>Run Error</h3><pre class="code-box mono">' + esc(run.error) + "</pre></div>" : "") +
      '<div class="detail-section"><h3>Checks</h3>' + checksHtml + "</div>" +
      '<div class="detail-section"><h3>Diff</h3>' + renderDiff(detail.diff) + "</div>" +
      '<div class="detail-section"><h3>Trace Timeline</h3>' + renderTrace(detail.trace) + "</div>" +
      '<div class="detail-section"><h3>Output</h3><pre class="code-box mono">' + esc(detail.output || "(empty)") + "</pre></div>" +
      (detail.stderr ? '<div class="detail-section"><h3>Stderr</h3><pre class="code-box mono">' + esc(detail.stderr) + "</pre></div>" : "") +
      '<div class="detail-section"><h3>Human Annotations</h3>' +
        annotsHtml +
        '<form id="annot-form" class="annot-form">' +
          '<div class="annot-row">' +
            '<input id="annot-reviewer" name="reviewer" placeholder="Reviewer name (e.g. alice)" required>' +
            '<select id="annot-verdict" name="verdict">' +
              '<option value="pass">pass</option>' +
              '<option value="fail">fail</option>' +
              '<option value="uncertain">uncertain</option>' +
            "</select>" +
          "</div>" +
          '<textarea id="annot-notes" name="notes" rows="2" placeholder="Annotation notes..."></textarea>' +
          '<div class="annot-row">' +
            '<button class="primary" type="submit">Save Annotation</button>' +
            '<span id="annot-status" class="muted"></span>' +
          "</div>" +
        "</form>" +
      "</div>";

    const form = el("annot-form");
    form.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const statusEl = el("annot-status");
      statusEl.textContent = "Saving...";
      const url = "/api/trial/" +
        encodeURIComponent(run.task) + "/" +
        encodeURIComponent(run.config_slug) + "/" +
        encodeURIComponent(run.trial_id) + "/annotate";
      try {
        const res = await fetch(url, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            reviewer: el("annot-reviewer").value.trim(),
            verdict: el("annot-verdict").value,
            notes: el("annot-notes").value,
          }),
        });
        const body = await res.json();
        if (!res.ok) {
          statusEl.textContent = "Error: " + (body.error || res.status);
          return;
        }
        await Promise.all([loadTrials(), loadTrialDetail(state.selected)]);
      } catch (err) {
        statusEl.textContent = "Error: " + err;
      }
    });
  }

  async function loadSummary() {
    const res = await fetch("/api/summary");
    if (res.ok) renderSummary(await res.json());
  }

  async function loadTrials() {
    const params = new URLSearchParams();
    if (el("filter-task").value) params.set("task", el("filter-task").value);
    if (el("filter-config").value) params.set("config", el("filter-config").value);
    if (el("filter-verdict").value) params.set("verdict", el("filter-verdict").value);
    el("btn-uncertain").classList.toggle("active", el("filter-verdict").value === "uncertain");
    const qs = params.toString();
    const res = await fetch("/api/trials" + (qs ? "?" + qs : ""));
    if (res.ok) renderTrials(await res.json());
  }

  async function loadTrialDetail(sel) {
    if (!sel) return;
    const url = "/api/trial/" +
      encodeURIComponent(sel.task) + "/" +
      encodeURIComponent(sel.config_slug) + "/" +
      encodeURIComponent(sel.trial_id);
    const res = await fetch(url);
    if (res.ok) renderTrialDetail(await res.json());
  }

  async function refreshAll() {
    await Promise.all([loadSummary(), loadTrials()]);
  }

  el("filter-task").addEventListener("change", loadTrials);
  el("filter-config").addEventListener("change", loadTrials);
  el("filter-verdict").addEventListener("change", loadTrials);
  el("btn-refresh").addEventListener("click", () => {
    refreshAll();
    if (state.selected) loadTrialDetail(state.selected);
  });
  el("btn-uncertain").addEventListener("click", () => {
    const sel = el("filter-verdict");
    sel.value = sel.value === "uncertain" ? "" : "uncertain";
    loadTrials();
  });
  el("toggle-autorefresh").addEventListener("change", (ev) => {
    if (state.timer) { clearInterval(state.timer); state.timer = null; }
    if (ev.target.checked) state.timer = setInterval(refreshAll, 3000);
  });
  el("btn-theme").addEventListener("click", () => {
    const root = document.documentElement;
    const cur = root.getAttribute("data-theme");
    root.setAttribute("data-theme", cur === "dark" ? "light" : "dark");
  });

  refreshAll();
})();
</script>
</body>
</html>
""".replace("__DARK_THEME_VARS__", _DARK_THEME_VARS)
