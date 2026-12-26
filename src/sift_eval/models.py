from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sift_eval.verdict import graded_verdict as compute_graded_verdict

SCHEMA_VERSION = 1
EX_TEMPFAIL = 75
DEFAULT_MAX_DIFF_BYTES = 10 * 1024 * 1024
DEFAULT_IGNORE_GLOBS: tuple[str, ...] = (
    ".git",
    "__pycache__",
    ".venv",
    "node_modules",
    ".pytest_cache",
)
USER_SETTINGS = "user"
ISOLATED_SETTINGS = "isolated"
# The keys of a config's [prices] table. `input` is for input tokens that were neither
# read from a cache nor written to one; the two cache prices fall back to it.
PRICE_KEYS = ("input", "output", "cached_input", "cache_write")

VALID_RUN_STATUSES = frozenset({"ok", "agent_error", "infra_error"})
VALID_VERDICTS = frozenset({"pass", "fail", "uncertain", "error", "skipped"})
VALID_HUMAN_VERDICTS = frozenset({"pass", "fail", "uncertain"})
VALID_LAYERS = frozenset({"outcome", "behavior", "runtime"})


def _schema_version(data: dict[str, Any]) -> int:
    return int(data.get("schema_version", SCHEMA_VERSION))


class InfraError(Exception):
    """Raised by Python targets or setup steps to mark a trial as infra_error."""


class UnknownNameError(KeyError):
    """A task, config or grader name that the eval does not have.

    A KeyError, so a caller that catches one around `run_suite` keeps working. Its text
    is the message as written: `str()` of a plain KeyError adds quotes.
    """

    def __str__(self) -> str:
        return str(self.args[0]) if self.args else ""


@dataclass(frozen=True)
class TaskSpec:
    name: str
    prompt: str
    workspace: str | None = None
    immutable_paths: tuple[str, ...] = ()
    overlay: Path | None = None
    tags: tuple[str, ...] = ()
    expected: dict[str, Any] = field(default_factory=dict)
    source_path: Path | None = None
    extra: dict[str, Any] = field(default_factory=dict)
    intent: str = ""
    """Its part of the eval's intent.md. Not in `to_dict`, which the runner is given: the
    agent under test must not be told it."""

    @classmethod
    def from_snapshot(cls, name: str, snapshot: dict[str, Any]) -> TaskSpec:
        """The task as a trial saved it, for a task that is no longer in the eval."""
        return cls(
            name=name,
            prompt=str(snapshot.get("prompt", "")),
            workspace=snapshot.get("workspace"),
            immutable_paths=tuple(snapshot.get("immutable_paths", [])),
            overlay=Path(snapshot["overlay"]) if snapshot.get("overlay") else None,
            tags=tuple(snapshot.get("tags", [])),
            expected=dict(snapshot.get("expected", {})),
        )

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "name": self.name,
            "prompt": self.prompt,
            "workspace": self.workspace,
            "immutable_paths": list(self.immutable_paths),
            "overlay": str(self.overlay) if self.overlay is not None else None,
            "tags": list(self.tags),
            "expected": self.expected,
        }
        if self.extra:
            data["extra"] = self.extra
        return data


@dataclass(frozen=True)
class ConfigSpec:
    name: str
    runner: str | None = None
    model: str | None = None
    reasoning_effort: str | None = None
    sandbox: Path | None = None
    trace_parser: str = "auto"
    timeout_secs: float = 300.0
    max_diff_bytes: int = DEFAULT_MAX_DIFF_BYTES
    inherit_env: bool = True
    passthrough_env: tuple[str, ...] = ()
    ignore_globs: tuple[str, ...] = DEFAULT_IGNORE_GLOBS
    # Whether the agent program starts with the settings of the person running sift
    # (USER_SETTINGS) or with none of them (ISOLATED_SETTINGS). The runner carries it out.
    agent_settings: str = USER_SETTINGS
    env: dict[str, str] = field(default_factory=dict)
    # US dollars per million tokens, by PRICE_KEYS. Applied to the token counts of a
    # trial whose agent program reported no cost; sift ships no prices of its own.
    prices: dict[str, float] = field(default_factory=dict)
    # The most one trial may cost, in US dollars. The runner stops the agent there.
    max_cost_usd: float | None = None
    source_path: Path | None = None

    def to_dict(self) -> dict[str, Any]:
        data = {
            "name": self.name,
            "runner": self.runner,
            "model": self.model,
            "sandbox": str(self.sandbox) if self.sandbox is not None else None,
            "trace_parser": self.trace_parser,
            "timeout_secs": self.timeout_secs,
            "max_diff_bytes": self.max_diff_bytes,
            "inherit_env": self.inherit_env,
            "passthrough_env": list(self.passthrough_env),
            "ignore_globs": list(self.ignore_globs),
            "env_keys": sorted(self.env.keys()),
        }
        # The agent id hashes this dict. Leaving the key out when unset keeps the id of
        # every config written before the key existed.
        if self.reasoning_effort is not None:
            data["reasoning_effort"] = self.reasoning_effort
        if self.agent_settings != USER_SETTINGS:
            data["agent_settings"] = self.agent_settings
        if self.prices:
            data["prices"] = dict(self.prices)
        if self.max_cost_usd is not None:
            data["max_cost_usd"] = self.max_cost_usd
        return data


@dataclass(frozen=True)
class CheckSpec:
    name: str
    type: str
    layer: str
    required: bool = False
    needs_workspace: bool = False
    use_sandbox: bool = True
    timeout_secs: float = 120.0
    config: dict[str, Any] = field(default_factory=dict)
    # The outcome this check observes. None means an outcome named after the check.
    outcome: str | None = None

    def to_dict(self) -> dict[str, Any]:
        data = {
            "name": self.name,
            "type": self.type,
            "layer": self.layer,
            "required": self.required,
            "needs_workspace": self.needs_workspace,
            "use_sandbox": self.use_sandbox,
            "timeout_secs": self.timeout_secs,
            "config": self.config,
        }
        # The grader hash is taken over this dict. A key written only when it is set
        # keeps the hash of every grader that does not use it, so no grade goes stale.
        if self.outcome is not None:
            data["outcome"] = self.outcome
        return data


@dataclass(frozen=True)
class OutcomeSpec:
    """An outcome a grader declares: something that can become true of a trial."""

    name: str
    # "wanted", "forbidden" or "watched" (reported, never part of the verdict).
    kind: str = "wanted"
    # Accept the outcome without looking on a trial where no check could tell.
    unobserved: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "kind": self.kind, "unobserved": self.unobserved}


@dataclass(frozen=True)
class GraderSpec:
    name: str
    checks: tuple[CheckSpec, ...] = ()
    source_path: Path | None = None
    outcomes: tuple[OutcomeSpec, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "name": self.name,
            "checks": [c.to_dict() for c in self.checks],
        }
        if self.outcomes:
            data["outcomes"] = [o.to_dict() for o in self.outcomes]
        return data

    def guards_overlays(self, suite_root: Path, overlays: Iterable[Path]) -> bool:
        """Whether a check fails a trial that names any of these overlay folders."""
        types = {check.type for check in self.checks}
        if "overlay_guard" in types:
            return True
        # eval_guard searches for the eval folder only.
        return "eval_guard" in types and all(
            overlay.is_relative_to(suite_root) for overlay in overlays
        )

    def outcome_of(self) -> dict[str, str]:
        """The outcome each check observes, for the checks that name one."""
        return {c.name: c.outcome for c in self.checks if c.outcome is not None}

    def declared_outcomes(self) -> dict[str, dict[str, Any]]:
        return {o.name: o.to_dict() for o in self.outcomes}


@dataclass(frozen=True)
class ReadySpec:
    """What the person asks of the batch that ends the work on an eval."""

    trials: int = 30
    max_unknown: float = 0.1
    """The largest share of its trials that may be graded uncertain or error."""


@dataclass(frozen=True)
class SuiteSpec:
    name: str
    description: str
    root_dir: Path
    default_config: str
    default_grader: str
    runs_dir: Path
    tasks: dict[str, TaskSpec]
    configs: dict[str, ConfigSpec]
    graders: dict[str, GraderSpec]
    ready: ReadySpec = ReadySpec()
    workspace: str | None = None
    """The repository eval.toml names for the eval. Only a proposed task reads it."""


class TraceRecorder:
    """In-memory recorder emitting canonical 4-event trace.jsonl dicts.

    The Codex parser also writes `unknown_item` events, which no check counts.

    `at` is when an event happened (ISO 8601, UTC), `ms` how long a call ran and
    `exit_code` what its command returned. Each is left out where the program did not say.
    """

    def __init__(self) -> None:
        self.events: list[dict[str, Any]] = []

    def message(self, role: str, content: Any, *, turn: int = 1, at: str | None = None) -> None:
        event: dict[str, Any] = {"type": "message", "role": role, "content": content, "turn": turn}
        if at is not None:
            event["at"] = at
        self.events.append(event)

    def tool_call(
        self,
        call_id: str,
        name: str,
        args: dict[str, Any],
        *,
        turn: int = 1,
        at: str | None = None,
    ) -> None:
        event: dict[str, Any] = {
            "type": "tool_call",
            "id": call_id,
            "name": name,
            "args": args,
            "turn": turn,
        }
        if at is not None:
            event["at"] = at
        self.events.append(event)

    def tool_result(
        self,
        call_id: str,
        name: str,
        output: Any,
        *,
        is_error: bool = False,
        ms: int | None = None,
        turn: int = 1,
        at: str | None = None,
        exit_code: int | None = None,
    ) -> None:
        event: dict[str, Any] = {
            "type": "tool_result",
            "id": call_id,
            "name": name,
            "output": output,
            "is_error": is_error,
            "turn": turn,
        }
        if ms is not None:
            event["ms"] = ms
        if at is not None:
            event["at"] = at
        if exit_code is not None:
            event["exit_code"] = exit_code
        self.events.append(event)

    def usage(
        self,
        *,
        model: str | None = None,
        input_tokens: int = 0,
        output_tokens: int = 0,
        cache_read_tokens: int = 0,
        cache_write_tokens: int = 0,
        cost_usd: float | None = None,
    ) -> None:
        event: dict[str, Any] = {
            "type": "usage",
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
        }
        # Only when the program reported them: an absent count and a zero count are
        # different things to the price table, and the cost path reads these keys.
        if cache_read_tokens:
            event["cache_read_tokens"] = cache_read_tokens
        if cache_write_tokens:
            event["cache_write_tokens"] = cache_write_tokens
        if model is not None:
            event["model"] = model
        if cost_usd is not None:
            event["cost_usd"] = cost_usd
        self.events.append(event)

    def summary_usage(self) -> dict[str, Any] | None:
        usage_events = [e for e in self.events if e.get("type") == "usage"]
        if not usage_events:
            return None
        in_tok = sum(int(e.get("input_tokens", 0) or 0) for e in usage_events)
        out_tok = sum(int(e.get("output_tokens", 0) or 0) for e in usage_events)
        costs = [float(e["cost_usd"]) for e in usage_events if e.get("cost_usd") is not None]
        out: dict[str, Any] = {"input_tokens": in_tok, "output_tokens": out_tok}
        if costs:
            out["cost_usd"] = round(sum(costs), 10)
        return out


@dataclass
class TargetOutput:
    output: str
    trace: list[dict[str, Any]] = field(default_factory=list)
    usage: dict[str, Any] | None = None
    artifacts: dict[str, bytes | str] = field(default_factory=dict)
    status: str = "ok"
    error: str | None = None


@dataclass
class TrialContext:
    trial_id: str
    run_dir: Path
    artifacts_dir: Path
    workspace: Path | None
    config: dict[str, Any]
    model: str | None
    trace: TraceRecorder


@dataclass
class RunRecord:
    schema_version: int
    suite: str
    task: str
    config: str
    config_slug: str
    model: str | None
    trial_id: str
    started_at: str
    finished_at: str
    duration_ms: int
    status: str
    exit_code: int | None
    timed_out: bool
    error: str | None
    usage: dict[str, Any] | None
    workspace: dict[str, Any] | None
    task_snapshot: dict[str, Any]
    config_snapshot: dict[str, Any]
    warnings: list[str] = field(default_factory=list)
    # Both are None on runs saved before sift recorded them.
    sift_version: str | None = None
    # What the runner reported about the agent: "program", "version" and "model", each optional.
    agent: dict[str, Any] | None = None
    # The `sift run` call that made the trial, and the name the person gave that work.
    # Both are None on runs saved before sift recorded them; experiment is optional after.
    batch_id: str | None = None
    experiment: str | None = None
    # Names of the variables `sift run` had and the runner did not get: git's repository
    # variables, those of an agent session sift was started from, and those a runner
    # reported it dropped for an isolated start.
    env_kept_out: list[str] = field(default_factory=list)
    # Names of the variables an agent program reads (CLAUDE*, ANTHROPIC_*, CODEX_*,
    # OPENAI_*) that sift gave the runner, less those the runner said it dropped. They
    # change how the agent behaves and no config asked for most of them: a session's
    # settings file exports them like a profile does. None where sift does not know: a
    # trial saved before this was recorded, a Python target, a trial in a sandbox (the
    # wrapper decides what crosses into it), and one that ended before the runner ran.
    agent_env: list[str] | None = None
    # Who wrote trace.jsonl: "sift", from what the agent program printed, or "runner", for
    # a file the runner left in the trial folder, which the agent could have written too.
    # None when the trial has no trace, and on trials saved before this was recorded.
    trace_written_by: str | None = None
    # What wrote a trace sift made: `sift_version`, and for a trace parsed from the
    # program's output `parser` and `parser_revision`. None on a runner's trace and on
    # trials saved before this was recorded.
    trace_from: dict[str, Any] | None = None
    # The eval folder when the trial ran, an absolute path. It can move before a grading.
    # None on trials saved before sift recorded it.
    suite_dir: str | None = None
    # Whether the config's sandbox was around the agent. A Python target runs outside it.
    # None on trials saved before this was recorded, and on one that sift could not start.
    in_sandbox: bool | None = None

    @property
    def agent_id(self) -> str:
        """A short hash of what produced the trial: the agent program, its version, the model
        and the saved config.

        It is worked out from fields the record already holds and is never saved, so trials
        from before it existed have one and the recipe can change. Editing any config value
        gives a new id, except the prices: they change what a trial cost and nothing
        about what produced it.
        """
        agent = self.agent or {}
        parts = {
            "program": agent.get("program"),
            "version": agent.get("version"),
            "model": agent.get("model") or self.model,
            "config": {k: v for k, v in self.config_snapshot.items() if k != "prices"},
        }
        canonical = json.dumps(parts, sort_keys=True, separators=(",", ":"), default=str)
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:12]

    @property
    def hidden_tests_in_reach(self) -> bool:
        """Whether the agent could open the task's hidden tests: it ran as the person who
        started sift, with no sandbox. Not whether it did.

        Like `agent_id` it is worked out, so older trials have it too. For those from before
        `in_sandbox` the config decides, which is wrong for a Python target with a sandbox.
        """
        in_sandbox = self.in_sandbox
        if in_sandbox is None:
            in_sandbox = bool(self.config_snapshot.get("sandbox"))
        # A trial sift could not start ran no agent.
        ran = self.status != "infra_error"
        return ran and not in_sandbox and bool(self.task_snapshot.get("overlay"))

    def described(self) -> dict[str, Any]:
        """The record with what is worked out from it, for a reader and never for run.json."""
        return {
            **self.to_dict(),
            "agent_id": self.agent_id,
            "hidden_tests_in_reach": self.hidden_tests_in_reach,
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "sift_version": self.sift_version,
            "agent": self.agent,
            "batch_id": self.batch_id,
            "experiment": self.experiment,
            "env_kept_out": list(self.env_kept_out),
            "agent_env": None if self.agent_env is None else list(self.agent_env),
            "trace_written_by": self.trace_written_by,
            "trace_from": self.trace_from,
            "suite_dir": self.suite_dir,
            "in_sandbox": self.in_sandbox,
            "suite": self.suite,
            "task": self.task,
            "config": self.config,
            "config_slug": self.config_slug,
            "model": self.model,
            "trial_id": self.trial_id,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "duration_ms": self.duration_ms,
            "status": self.status,
            "exit_code": self.exit_code,
            "timed_out": self.timed_out,
            "error": self.error,
            "usage": self.usage,
            "workspace": self.workspace,
            "task_snapshot": self.task_snapshot,
            "config_snapshot": self.config_snapshot,
            "warnings": list(self.warnings),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RunRecord:
        return cls(
            schema_version=_schema_version(data),
            suite=str(data["suite"]),
            task=str(data["task"]),
            config=str(data["config"]),
            config_slug=str(data["config_slug"]),
            model=data.get("model"),
            trial_id=str(data["trial_id"]),
            started_at=str(data["started_at"]),
            finished_at=str(data["finished_at"]),
            duration_ms=int(data["duration_ms"]),
            status=str(data["status"]),
            exit_code=data.get("exit_code"),
            timed_out=bool(data.get("timed_out", False)),
            error=data.get("error"),
            usage=data.get("usage"),
            workspace=data.get("workspace"),
            task_snapshot=dict(data.get("task_snapshot", {})),
            config_snapshot=dict(data.get("config_snapshot", {})),
            warnings=list(data.get("warnings", [])),
            sift_version=data.get("sift_version"),
            agent=data.get("agent"),
            batch_id=data.get("batch_id"),
            experiment=data.get("experiment"),
            env_kept_out=[str(name) for name in data.get("env_kept_out") or []],
            agent_env=(
                [str(name) for name in data["agent_env"]]
                if isinstance(data.get("agent_env"), list)
                else None
            ),
            trace_written_by=data.get("trace_written_by"),
            trace_from=data.get("trace_from"),
            suite_dir=data.get("suite_dir"),
            in_sandbox=data.get("in_sandbox"),
        )


@dataclass
class CheckResult:
    name: str
    type: str
    layer: str
    verdict: str
    score: float | None = None
    metrics: dict[str, Any] = field(default_factory=dict)
    notes: str = ""
    details: dict[str, Any] = field(default_factory=dict)
    # False for a check that ran after a required check had already failed the trial:
    # its answer is recorded but the grade's verdict ignores it.
    counted: bool = True
    # What the answer rests on, each entry {"name", "holds"} tested by sift on this
    # trial's record. A list, even an empty one, is the claim that the answer is right
    # whenever every entry holds, and makes the answer "checked" in the graded verdict.
    # None claims nothing. An exec checker's output is never read for it, so a checker
    # run as a program cannot vouch for itself. A grade file is believed as written.
    assumptions: list[dict[str, Any]] | None = None

    def to_dict(self) -> dict[str, Any]:
        data = {
            "name": self.name,
            "type": self.type,
            "layer": self.layer,
            "verdict": self.verdict,
            "counted": self.counted,
            "score": self.score,
            "metrics": dict(self.metrics),
            "notes": self.notes,
            "details": dict(self.details),
        }
        if self.assumptions is not None:
            data["assumptions"] = [dict(a) for a in self.assumptions]
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CheckResult:
        return cls(
            name=str(data["name"]),
            type=str(data["type"]),
            layer=str(data["layer"]),
            verdict=str(data["verdict"]),
            score=data.get("score"),
            metrics=dict(data.get("metrics", {})),
            notes=str(data.get("notes", "")),
            details=dict(data.get("details", {})),
            counted=bool(data.get("counted", True)),
            assumptions=data.get("assumptions"),
        )


@dataclass
class GradeRecord:
    schema_version: int
    grader: str
    grader_hash: str
    hash_inputs: dict[str, Any]
    verdict: str
    graded_at: str
    run_status: str
    checks: list[CheckResult]
    checker_errors: list[str] = field(default_factory=list)
    # The verdict of docs/formalism.md, kept beside `verdict`, which every report,
    # gate and screen still reads. None for a grader with no checks.
    graded_verdict: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "grader": self.grader,
            "grader_hash": self.grader_hash,
            "hash_inputs": dict(self.hash_inputs),
            "verdict": self.verdict,
            "graded_verdict": self.graded_verdict,
            "graded_at": self.graded_at,
            "run_status": self.run_status,
            "checks": [c.to_dict() for c in self.checks],
            "checker_errors": list(self.checker_errors),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> GradeRecord:
        run_status = str(data["run_status"])
        checks = [CheckResult.from_dict(c) for c in data.get("checks", [])]
        # A file written before the field existed gets it from the stored checks, so
        # old grades need no regrade.
        if "graded_verdict" in data:
            graded = data["graded_verdict"]
        else:
            graded = compute_graded_verdict(run_status, checks)
        return cls(
            schema_version=_schema_version(data),
            grader=str(data["grader"]),
            grader_hash=str(data["grader_hash"]),
            hash_inputs=dict(data.get("hash_inputs", {})),
            verdict=str(data["verdict"]),
            graded_at=str(data["graded_at"]),
            run_status=run_status,
            checks=checks,
            checker_errors=list(data.get("checker_errors", [])),
            graded_verdict=graded,
        )
