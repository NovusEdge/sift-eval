from __future__ import annotations

import asyncio
import inspect
import json
import math
import os
import subprocess
import tempfile
import time
import traceback
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from sift_eval import __version__
from sift_eval.adapters.trace_parsers import (
    CUT_OFF_WARNING,
    PARSER_REVISION,
    parse_agent_output,
    reported_model,
    reported_setup,
    resolve_parser,
)
from sift_eval.batches import RunProgress, checked_name, save_batch_name
from sift_eval.cross_os import command_words
from sift_eval.eval_hashes import hash_eval
from sift_eval.grader import checks_outside_sandbox_warning, grade_run
from sift_eval.models import (
    EX_TEMPFAIL,
    ISOLATED_SETTINGS,
    SCHEMA_VERSION,
    USER_SETTINGS,
    ConfigSpec,
    GraderSpec,
    InfraError,
    RunRecord,
    SuiteSpec,
    TargetOutput,
    TaskSpec,
    TraceRecorder,
    TrialContext,
    UnknownNameError,
)
from sift_eval.outside_workspace import WARNING_PREFIX as OUTSIDE_WORKSPACE_WARNING
from sift_eval.outside_workspace import outside_workspace
from sift_eval.proc import as_they_end, build_sandbox_argv, run_process, worker_pool
from sift_eval.spending import SpendingLimit, refuse_configs_without_a_limit
from sift_eval.store import (
    atomic_write_json,
    discover_runs,
    load_suite,
    load_trace,
    make_config_slug,
    make_trial_id,
    read_trace_jsonl,
    run_dir_for,
    set_aside,
    utc_now_iso,
    write_trace_jsonl,
)
from sift_eval.trajectory_file import TRAJECTORY_FILE, record_trajectory, trajectory_summary
from sift_eval.versions import store_versions
from sift_eval.workspace import (
    ProvisionedWorkspace,
    WorkspaceError,
    capture_diff,
    provision_workspace,
)


@dataclass
class RunSummary:
    executed: int
    ok: int
    agent_error: int
    infra_error: int
    graded: int
    runs: list[tuple[Path, RunRecord]]
    batch_id: str | None = None
    batch_name: str | None = None
    # Trials that `max_cost_usd` left no room for.
    not_started: int = 0
    # What the person should know about the whole call, as opposed to one trial.
    warnings: list[str] = field(default_factory=list)


# What `git rev-parse --local-env-vars` lists: the variables that tie git to one repository.
# git sets some for a hook and for `rebase --exec`; passed on to an agent, they would turn
# its git commands from the workspace to the repository sift was started in.
_GIT_REPOSITORY_ENV = frozenset(
    {
        "GIT_ALTERNATE_OBJECT_DIRECTORIES",
        "GIT_COMMON_DIR",
        "GIT_CONFIG",
        "GIT_CONFIG_COUNT",
        "GIT_CONFIG_PARAMETERS",
        "GIT_DIR",
        "GIT_GRAFT_FILE",
        "GIT_IMPLICIT_WORK_TREE",
        "GIT_INDEX_FILE",
        "GIT_NO_REPLACE_OBJECTS",
        "GIT_OBJECT_DIRECTORY",
        "GIT_PREFIX",
        "GIT_REPLACE_REF_BASE",
        "GIT_SHALLOW_FILE",
        "GIT_WORK_TREE",
    }
)


# What a Claude Code session exports to the commands it runs and what ties a `claude`
# process to that session: its ids, its task list, its effort level, and the socket and
# token of its message channel. `sift run` is often started from such a shell; a trial
# that inherited these wrote its tasks into the calling session's task list. Variables a
# person sets for a login or for configuration are not among them. The names are those
# on code.claude.com/docs/en/env-vars that Claude Code sets for its subprocesses, the
# shared task list, and three more seen in a session's shell (2.1.355) and in no doc:
# ENTRYPOINT, EXECPATH and SESSION_ATTENDED.
_CALLER_SESSION_ENV = frozenset(
    {
        "CLAUDECODE",
        "CLAUDE_CODE_BRIDGE_SESSION_ID",
        "CLAUDE_CODE_ENTRYPOINT",
        "CLAUDE_CODE_EXECPATH",
        "CLAUDE_CODE_SESSION_ATTENDED",
        "CLAUDE_CODE_SESSION_ID",
        "CLAUDE_CODE_TASK_LIST_ID",
        "CLAUDE_EFFORT",
        "CLAUDE_JOB_DIR",
        "CLAUDE_PID",
    }
)
_CALLER_SESSION_ENV_PREFIXES = ("CLAUDE_CODE_CHILD_", "CLAUDE_CODE_MESSAGING_")


def _is_kept_out_of_a_trial(name: str) -> bool:
    return (
        name in _GIT_REPOSITORY_ENV
        or name in _CALLER_SESSION_ENV
        or name.startswith(_CALLER_SESSION_ENV_PREFIXES)
    )


# What the variables that Claude Code and Codex read start with. pi and opencode are not
# covered: their names were not looked up.
_AGENT_PROGRAM_ENV_PREFIXES = ("CLAUDE", "ANTHROPIC_", "CODEX_", "OPENAI_")


def _agent_env_and_kept_out(
    runner_env: dict[str, str], cfg: ConfigSpec, dropped_by_runner: Sequence[str]
) -> tuple[list[str] | None, list[str]]:
    """The names of the agent-program variables sift gave the runner and the runner did
    not drop, and of all that was kept from the agent: by sift, and by a runner that
    reported so in agent.json."""
    kept_out = sorted({*dropped_by_runner, *_inherited_env_kept_out(cfg)})
    if cfg.sandbox is not None:
        # The wrapper decides what crosses into the sandbox: docker.py forwards SIFT_* and
        # the passthrough names only, nix-develop.py everything. sift cannot tell which.
        return None, kept_out
    agent_env = sorted(
        name
        for name in runner_env
        if name.startswith(_AGENT_PROGRAM_ENV_PREFIXES) and name not in dropped_by_runner
    )
    return agent_env, kept_out


def _inherited_env_kept_out(cfg: ConfigSpec) -> list[str]:
    """The names, never the values, of what `sift run` had and the runner did not get."""
    if not cfg.inherit_env:
        return []
    # A name the config sets itself reaches the runner with the config's value.
    return sorted(
        name for name in os.environ if _is_kept_out_of_a_trial(name) and name not in cfg.env
    )


def _build_runner_env(
    suite: SuiteSpec,
    task: TaskSpec,
    cfg: ConfigSpec,
    *,
    model: str | None,
    trial_id: str,
    run_dir: Path,
    workspace: Path | None,
) -> dict[str, str]:
    if cfg.inherit_env:
        env = {
            key: value for key, value in os.environ.items() if not _is_kept_out_of_a_trial(key)
        }
    else:
        env = {}
        if "PATH" in os.environ:
            env["PATH"] = os.environ["PATH"]
        for key in cfg.passthrough_env:
            if key in os.environ:
                env[key] = os.environ[key]
    env.update(cfg.env)
    env["SIFT_SUITE"] = suite.name
    env["SIFT_TASK"] = task.name
    env["SIFT_CONFIG"] = cfg.name
    env["SIFT_MODEL"] = model or ""
    env["SIFT_REASONING_EFFORT"] = cfg.reasoning_effort or ""
    env["SIFT_AGENT_SETTINGS"] = cfg.agent_settings
    env["SIFT_MAX_COST_USD"] = "" if cfg.max_cost_usd is None else str(cfg.max_cost_usd)
    env["SIFT_PROMPT"] = task.prompt
    env["SIFT_TRIAL"] = trial_id
    env["SIFT_RUN_DIR"] = str(run_dir)
    if workspace is not None:
        env["SIFT_WORKSPACE"] = str(workspace)
    else:
        env.pop("SIFT_WORKSPACE", None)
    forward_keys = list(dict.fromkeys([*cfg.passthrough_env, *cfg.env.keys()]))
    if forward_keys:
        env["SIFT_PASSTHROUGH_ENV"] = ",".join(forward_keys)
    else:
        env.pop("SIFT_PASSTHROUGH_ENV", None)
    # Without the overlay's path and the expected answer: the runner starts the agent, and
    # what is in its environment the agent can read. The overlay holds the hidden tests,
    # and `expected` is what a decision_model check shows its judge.
    task_for_runner = {**task.to_dict(), "overlay": None, "expected": {}}
    env["SIFT_TASK_JSON"] = json.dumps(task_for_runner, sort_keys=True)
    env["SIFT_CONFIG_JSON"] = json.dumps(cfg.to_dict(), sort_keys=True)
    return env


def _unsandboxed_overlay_warning(
    suite_root: Path,
    tasks: Sequence[TaskSpec],
    cfgs: Sequence[ConfigSpec],
    grader: GraderSpec | None = None,
) -> str | None:
    """Hidden tests are kept out of the workspace in every case, and out of the agent's
    reach only in a sandbox: without one the agent runs as the person and can read the
    overlay folder where it lies."""
    with_overlay = sorted(task.name for task in tasks if task.overlay is not None)
    unsandboxed = sorted(cfg.name for cfg in cfgs if cfg.sandbox is None)
    if not with_overlay or not unsandboxed:
        return None
    warning = (
        f"hidden tests of {', '.join(with_overlay)} can be read by the agent: "
        f"{', '.join(unsandboxed)} has no sandbox, so the agent can open the overlay folder"
    )
    overlays = [task.overlay for task in tasks if task.overlay is not None]
    if grader is not None and not grader.guards_overlays(suite_root, overlays):
        warning += (
            f"; grader {grader.name} has no overlay_guard check, so a trial that opens it "
            "can still pass"
        )
    return warning


def _workspace_location_warning(
    suite_root: Path, tasks: Sequence[TaskSpec], cfgs: Sequence[ConfigSpec]
) -> str | None:
    """Workspaces made next to the eval leave its files one listing away from an agent that
    runs without a sandbox, graders, hidden tests and earlier trials included."""
    if not any(task.workspace for task in tasks) or all(cfg.sandbox is not None for cfg in cfgs):
        return None
    made_in = Path(tempfile.gettempdir()).resolve()
    suite_root = suite_root.resolve()
    try:
        home = Path.home().resolve()
    except RuntimeError:
        # No HOME and no password entry, as in some containers.
        home = None
    for near in (suite_root, *list(suite_root.parents)[:2]):
        # Everything a person has is under these, so they say nothing about this eval.
        if near == home or near == Path(near.anchor):
            break
        if made_in == near or near in made_in.parents:
            inside = "" if made_in == near else f", inside {near}"
            return (
                f"workspaces are created in {made_in}{inside}, which also holds the "
                f"eval {suite_root}: an agent that lists the folders above its workspace "
                "finds the eval's files, such as its graders, hidden tests and earlier "
                "trials. Point TMPDIR at a folder elsewhere"
            )
    return None


def _worked_outside_warning(trials: Sequence[tuple[Path, RunRecord]]) -> str | None:
    """What an agent did outside its workspace is in no diff, so no check has seen it."""
    outside = [
        str(trial_dir)
        for trial_dir, run in trials
        if any(warning.startswith(OUTSIDE_WORKSPACE_WARNING) for warning in run.warnings)
    ]
    if not outside:
        return None
    return (
        f"{len(outside)} trial(s) wrote or ran commands outside their workspace, which their "
        f"diff does not show; see `sift inspect` on {', '.join(outside)}"
    )


def _cut_off_warning(trials: Sequence[tuple[Path, RunRecord]]) -> str | None:
    """Such a trial is graded like any other, so its fail reads as a wrong answer."""
    cut_off = [str(trial_dir) for trial_dir, run in trials if CUT_OFF_WARNING in run.warnings]
    if not cut_off:
        return None
    return (
        f"{len(cut_off)} trial(s) ended because the model reached its output token limit, "
        f"not because the agent was done: {', '.join(cut_off)}"
    )


# As sift_eval.mcp_server has them, which is not imported here: it loads FastMCP.
SIFT_TOOL_NAMES = {
    "close_request",
    "list_check_types",
    "list_evals",
    "list_trials",
    "list_unchecked",
    "propose_change",
    "propose_hidden_tests",
    "propose_task",
    "read_eval",
    "read_hidden_tests",
    "read_proposal",
    "read_report",
    "read_requests",
    "read_trial",
    "regrade",
    "reply_to_proposal",
    "try_on_examples",
}


def sift_tools_warning(trials: Sequence[tuple[Path, RunRecord]]) -> str | None:
    """An agent under test that has sift's tools can read the graders and earlier trials.

    Clients put a server's name before a tool's, as in `mcp__sift__read_eval` and
    `sift_read_eval`. The person chose that name, so only the end is compared.
    """
    with_tools = []
    for trial_dir, run in trials:
        servers = ((run.agent or {}).get("loaded") or {}).get("mcp_servers") or []
        events, _ = load_trace(trial_dir / "trace.jsonl")
        called = (str(e.get("name", "")) for e in events if e.get("type") == "tool_call")
        if "sift" in servers or any(
            name.endswith(f"_{tool}") for name in called for tool in SIFT_TOOL_NAMES
        ):
            with_tools.append(str(trial_dir))
    if not with_tools:
        return None
    return (
        f"{len(with_tools)} trial(s) had the tools of `sift mcp`, with which an agent can read "
        "graders and earlier trials: remove that server from the settings and the repository "
        f"the agent under test uses; see {', '.join(with_tools)}"
    )


def _overlay_named_warnings(task: TaskSpec, cfg: ConfigSpec, agent_output: str) -> list[str]:
    """A trial whose agent printed the overlay folder's path, when it could have read it.

    A hit says the agent knew where the hidden tests are. No hit says little: an agent
    can list a folder without printing its full path.
    """
    if task.overlay is None or cfg.sandbox is not None:
        return []
    path = str(task.overlay)
    # As it stands, as JSON writes it on Windows, and with the slashes some encoders escape.
    spellings = {path, json.dumps(path)[1:-1], path.replace("/", "\\/")}
    if not any(spelling in agent_output for spelling in spellings):
        return []
    return [
        f"the agent's output names the overlay folder {path}, where the task's hidden "
        "tests are, and the trial ran without a sandbox"
    ]


def _build_schedule(
    suite: SuiteSpec,
    task_specs: list[TaskSpec],
    pairs: list[tuple[ConfigSpec, str | None, str]],
    *,
    n: int | None,
    experiment: str | None,
) -> list[tuple[TaskSpec, ConfigSpec, str | None, str]]:
    # With an experiment, -n counts only its own trials, so a new experiment starts from zero.
    existing_runs, _ = discover_runs(suite.runs_dir, suite.name, experiment=experiment)
    counts: dict[tuple[str, str], int] = {}
    for _, r in existing_runs:
        if r.status in ("ok", "agent_error"):
            key = (r.task, r.config_slug)
            counts[key] = counts.get(key, 0) + 1

    shortfalls: list[tuple[TaskSpec, ConfigSpec, str | None, str, int]] = []
    for cfg, model, slug in pairs:
        for task in task_specs:
            if n is None:
                need = 1
            else:
                have = counts.get((task.name, slug), 0)
                need = max(0, n - have)
            if need > 0:
                shortfalls.append((task, cfg, model, slug, need))

    # Round-robin passes so partial execution stays balanced across tasks
    schedule: list[tuple[TaskSpec, ConfigSpec, str | None, str]] = []
    max_passes = max((s[4] for s in shortfalls), default=0)
    for pass_idx in range(max_passes):
        for task, cfg, model, slug, need in shortfalls:
            if pass_idx < need:
                schedule.append((task, cfg, model, slug))
    return schedule


_MAX_LISTED_PATHS = 20


def _planned_cells(
    schedule: Sequence[tuple[TaskSpec, ConfigSpec, str | None, str]],
) -> list[dict[str, Any]]:
    cells = Counter((task.name, slug) for task, _, _, slug in schedule)
    return [
        {"task": task, "config": slug, "trials": trials}
        for (task, slug), trials in cells.items()
    ]


def _finalize_workspace_diff(
    ws: ProvisionedWorkspace | None,
    run_dir: Path,
    *,
    status: str,
    max_diff_bytes: int,
) -> tuple[dict[str, Any] | None, str | None]:
    if ws is None:
        return None, None
    empty_meta = {
        "source": ws.source,
        # Where the agent worked. The folder is deleted after the trial; a check that
        # reads the trace later needs it to place a relative path.
        "path": str(ws.path),
        "baseline_tree_sha": ws.baseline_tree_sha,
        "changed_files": {"added": [], "modified": [], "deleted": []},
        "has_diff": False,
        "diff_truncated": False,
    }
    if status == "infra_error":
        return empty_meta, None
    try:
        captured = capture_diff(ws, max_diff_bytes=max_diff_bytes)
    except (subprocess.SubprocessError, OSError) as exc:
        if isinstance(exc, subprocess.CalledProcessError) and exc.stderr:
            stderr_text = (
                exc.stderr.decode("utf-8", "replace").strip()
                if isinstance(exc.stderr, bytes)
                else str(exc.stderr).strip()
            )
            detail = f": {stderr_text}" if stderr_text else ""
        else:
            detail = f": {exc}"
        # Without the flag a trial whose diff could not be read looks like one that changed
        # no file.
        failed_meta = {**empty_meta, "diff_capture_failed": True}
        return failed_meta, f"Workspace diff capture failed{detail}"
    if captured.patch_bytes:
        (run_dir / "diff.patch").write_bytes(captured.patch_bytes)
    return (
        {
            "source": ws.source,
            "path": str(ws.path),
            "baseline_tree_sha": ws.baseline_tree_sha,
            "changed_files": captured.changed_files,
            "has_diff": captured.has_diff,
            "diff_truncated": captured.truncated,
            # A list of every ignored file would let one build folder fill run.json.
            "ignored_paths": captured.ignored[:_MAX_LISTED_PATHS],
            "ignored_paths_count": len(captured.ignored),
            "uncaptured_paths": captured.not_captured[:_MAX_LISTED_PATHS],
            "uncaptured_paths_count": len(captured.not_captured),
        },
        None,
    )


@dataclass(frozen=True)
class _Batch:
    """One `sift run` call: every trial it starts carries its id and experiment, and
    notes its start in `progress`."""

    batch_id: str
    experiment: str | None
    progress: RunProgress


@dataclass
class _TrialStart:
    suite: SuiteSpec
    task: TaskSpec
    cfg: ConfigSpec
    model: str | None
    slug: str
    batch: _Batch
    trial_id: str
    run_dir: Path
    started_at: str
    t0: float
    ws: ProvisionedWorkspace | None = None
    failure: tuple[Path, RunRecord] | None = None


def _write_infra_error(start: _TrialStart, error: str) -> tuple[Path, RunRecord]:
    ws_meta, _ = _finalize_workspace_diff(
        start.ws, start.run_dir, status="infra_error", max_diff_bytes=start.cfg.max_diff_bytes
    )
    rec = RunRecord(
        schema_version=SCHEMA_VERSION,
        suite=start.suite.name,
        task=start.task.name,
        config=start.cfg.name,
        config_slug=start.slug,
        model=start.model,
        trial_id=start.trial_id,
        started_at=start.started_at,
        finished_at=utc_now_iso(),
        duration_ms=int((time.monotonic() - start.t0) * 1000),
        status="infra_error",
        exit_code=EX_TEMPFAIL,
        timed_out=False,
        error=error,
        usage=None,
        workspace=ws_meta,
        task_snapshot=start.task.to_dict(),
        config_snapshot=start.cfg.to_dict(),
        sift_version=__version__,
        batch_id=start.batch.batch_id,
        experiment=start.batch.experiment,
        suite_dir=str(start.suite.root_dir),
    )
    atomic_write_json(start.run_dir / "run.json", rec.to_dict())
    return start.run_dir, rec


def _begin_trial(
    suite: SuiteSpec,
    task: TaskSpec,
    cfg: ConfigSpec,
    model: str | None,
    slug: str,
    batch: _Batch,
) -> _TrialStart:
    trial_id = make_trial_id()
    run_dir = run_dir_for(suite.runs_dir, suite.name, task.name, slug, trial_id)
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "artifacts").mkdir(exist_ok=True)
    # Before the workspace is provisioned, which can take long.
    batch.progress.trial_started(trial_id, task.name, slug)
    start = _TrialStart(
        suite, task, cfg, model, slug, batch, trial_id, run_dir, utc_now_iso(), time.monotonic()
    )
    try:
        if task.workspace:
            start.ws = provision_workspace(task.workspace, ignore_globs=cfg.ignore_globs)
    except WorkspaceError as exc:
        start.failure = _write_infra_error(start, str(exc))
    return start


def _capture_trial_diff(
    start: _TrialStart, status: str, error: str | None
) -> tuple[dict[str, Any] | None, str, str | None]:
    """The workspace record, and the status and error once a failed capture is counted."""
    ws_meta, diff_error = _finalize_workspace_diff(
        start.ws, start.run_dir, status=status, max_diff_bytes=start.cfg.max_diff_bytes
    )
    if diff_error is None:
        return ws_meta, status, error
    return ws_meta, "agent_error", f"{error}; {diff_error}" if error else diff_error


_USAGE_NUMBERS = (
    "input_tokens",
    "output_tokens",
    "cache_read_tokens",
    "cache_write_tokens",
    "cost_usd",
)


def _usage_with_numbers_only(
    usage: dict[str, Any] | None,
) -> tuple[dict[str, Any] | None, list[str]]:
    """`usage` without the token counts and the cost that are not finite numbers, and
    the names of those left out.

    A runner's usage.json, which the agent can write too, and a Python target can hold
    any JSON there. The report, the prices and the `trajectory` check do arithmetic on
    these values: a 400-digit integer ended `sift report` with OverflowError.
    """

    def is_a_number(value: Any) -> bool:
        if isinstance(value, bool) or not isinstance(value, int | float):
            return False
        try:
            return math.isfinite(float(value))
        except OverflowError:
            return False

    if not isinstance(usage, dict):
        return usage, []
    not_numbers = [
        key
        for key in _USAGE_NUMBERS
        if usage.get(key) is not None and not is_a_number(usage[key])
    ]
    if not not_numbers:
        return usage, []
    return {key: value for key, value in usage.items() if key not in not_numbers}, not_numbers


def _with_cost_from_prices(
    usage: dict[str, Any] | None, prices: dict[str, float]
) -> dict[str, Any] | None:
    """`usage` with a cost worked out from the config's prices, where the agent program
    reported token counts and no cost. A cost the program reported is kept: it knows
    what it was charged, and the prices are the person's reading of a price list.

    A reported cost of 0 counts as none. opencode, and pi for a model it has no price
    for, print 0 beside real token counts, and those are the models a person writes a
    price table for.

    `input_tokens` holds the tokens read from a cache and written to one, for every
    parser, so those are taken out before the input price is applied.
    """
    if not usage or not prices or usage.get("cost_usd"):
        return usage

    def count(key: str) -> int:
        tokens = usage.get(key)
        if isinstance(tokens, bool) or not isinstance(tokens, int | float):
            return 0
        return int(tokens) if tokens > 0 and float(tokens).is_integer() else 0

    # Usage with no token count sift can read stays without a cost: a cost of 0 there
    # would read as a free trial.
    if not (count("input_tokens") or count("output_tokens")):
        return usage
    cache_read, cache_write = count("cache_read_tokens"), count("cache_write_tokens")
    fresh_input = max(count("input_tokens") - cache_read - cache_write, 0)
    per_token = {key: price / 1_000_000 for key, price in prices.items()}
    cost = (
        fresh_input * per_token["input"]
        + cache_read * per_token.get("cached_input", per_token["input"])
        + cache_write * per_token.get("cache_write", per_token["input"])
        + count("output_tokens") * per_token["output"]
    )
    if not math.isfinite(cost):
        return usage
    return {**usage, "cost_usd": round(cost, 10), "cost_from": "prices"}


def usage_with_cost(
    usage: dict[str, Any] | None,
    prices: dict[str, float],
    *,
    config_model: str | None,
    trial_model: str | None,
) -> tuple[dict[str, Any] | None, list[str]]:
    """`usage` as a trial saves it, and the warnings that go with it.

    Counts and a cost that are not finite numbers are left out. The config's prices
    give a cost where they apply: `sift run --model` runs one config with several
    models, and the config's one price table is right for at most one of them.
    """
    usage, not_numbers = _usage_with_numbers_only(usage)
    warnings = (
        [f"usage: {', '.join(not_numbers)} left out, not a number sift can count"]
        if not_numbers
        else []
    )
    if prices and trial_model != config_model:
        warnings.append(
            f"the config's prices were not applied: they are for its own model "
            f"({config_model or 'none set'}), and this trial ran with {trial_model}"
        )
        return usage, warnings
    return _with_cost_from_prices(usage, prices), warnings


def trace_origin(parser: str | None) -> dict[str, Any]:
    """What a trial saves about a trace sift wrote. `parser` is None for a Python
    target, whose trace comes from its own recorder."""
    origin: dict[str, Any] = {"sift_version": __version__}
    if parser is not None:
        origin.update(parser=parser, parser_revision=PARSER_REVISION)
    return origin


def _finalize_trial(
    start: _TrialStart,
    *,
    finished_at: str,
    duration_ms: int,
    status: str,
    exit_code: int,
    timed_out: bool,
    error: str | None,
    usage: dict[str, Any] | None,
    ws_meta: dict[str, Any] | None,
    in_sandbox: bool,
    warnings: list[str] | None = None,
    agent: dict[str, Any] | None = None,
    env_kept_out: list[str] | None = None,
    agent_env: list[str] | None = None,
    trace_written_by: str | None = None,
    trace_parser: str | None = None,
) -> tuple[Path, RunRecord]:
    suite, task, cfg, run_dir = start.suite, start.task, start.cfg, start.run_dir
    usage, usage_warnings = usage_with_cost(
        usage, cfg.prices, config_model=cfg.model, trial_model=start.model
    )
    if usage_warnings:
        warnings = [*(warnings or []), *usage_warnings]
    rec = RunRecord(
        schema_version=SCHEMA_VERSION,
        suite=suite.name,
        task=task.name,
        config=cfg.name,
        config_slug=start.slug,
        model=start.model,
        trial_id=start.trial_id,
        started_at=start.started_at,
        finished_at=finished_at,
        duration_ms=duration_ms,
        status=status,
        exit_code=exit_code,
        timed_out=timed_out,
        error=error,
        usage=usage,
        workspace=ws_meta,
        task_snapshot=task.to_dict(),
        config_snapshot=cfg.to_dict(),
        warnings=warnings or [],
        sift_version=__version__,
        agent=agent,
        batch_id=start.batch.batch_id,
        experiment=start.batch.experiment,
        env_kept_out=env_kept_out or [],
        agent_env=agent_env,
        trace_written_by=trace_written_by,
        trace_from=trace_origin(trace_parser) if trace_written_by == "sift" else None,
        suite_dir=str(suite.root_dir),
        in_sandbox=in_sandbox,
    )
    atomic_write_json(run_dir / "run.json", rec.to_dict())
    return run_dir, rec


_FILES_ONLY_SIFT_WRITES = ("grades", "run.json", "output.txt", "diff.patch", "stdout.txt", "stderr.txt")
# With a trace parser sift makes these from the program's output. Without one they are
# the runner's to write.
_FILES_A_PARSER_REPLACES = ("trace.jsonl", "usage.json", TRAJECTORY_FILE)


def _set_aside_found(run_dir: Path, names: Sequence[str]) -> list[str]:
    """Move files sift is about to write, or would later read as its own, out of the way.

    The trial folder is in reach of the agent, so a file found there may be the agent's:
    an empty trace.jsonl hid a forbidden tool call from the trajectory check, and a
    grade.json with the right hash would be read as a grade sift made. A link there made
    sift write through it: one from output.txt to trace.jsonl replaced the trace sift had
    just written. Each one is kept beside the record as NAME.found, for whoever looks
    into the trial.
    """
    warnings: list[str] = []
    for name in names:
        found = run_dir / name
        if not (found.is_symlink() or found.exists()):
            continue
        kept_as = set_aside(found)
        warnings.append(
            f"{name} was in the trial folder and sift did not write it; "
            f"not used, kept as {kept_as.name}"
        )
    return warnings


def _shows_no_model_call(parser: str, trace_file: Path, usage: dict[str, Any] | None) -> bool:
    """Whether the agent program's own output shows that no model took part.

    Such a trial says nothing about the agent: a saved login that could not be renewed
    ended eight trials this way, and they were graded as failures. Only output a parser
    could read counts, with no tool call in it and no token reported. Where the parser
    could not read the output, nothing is known and the trial stays the agent's failure.
    """
    if parser == "none" or not trace_file.is_file():
        return False
    if any((usage or {}).get(key) for key in ("input_tokens", "output_tokens")):
        return False
    return not any(event.get("type") == "tool_call" for event in read_trace_jsonl(trace_file))


def _read_runner_json(path: Path, warnings: list[str]) -> dict[str, Any] | None:
    """A JSON object the runner may leave in the run directory; a bad file becomes a warning."""
    if not path.is_file():
        return None
    try:
        parsed = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        warnings.append(f"invalid {path.name}: {exc.msg}")
        return None
    if not isinstance(parsed, dict):
        warnings.append(f"invalid {path.name}: expected JSON object")
        return None
    return parsed


def _read_agent_json(run_dir: Path, warnings: list[str]) -> dict[str, Any] | None:
    """What the runner reported about the agent, without the two fields it may not set.

    The file is also in reach of the agent itself, and reports and `sift inspect` read
    these fields from every saved trial.
    """
    agent = _read_runner_json(run_dir / "agent.json", warnings)
    if agent is None:
        return None
    # `loaded` comes only from what the program printed.
    agent.pop("loaded", None)
    kept_out = agent.get("env_kept_out")
    if kept_out is not None and not (
        isinstance(kept_out, list) and all(isinstance(name, str) for name in kept_out)
    ):
        del agent["env_kept_out"]
        warnings.append("agent.json: env_kept_out must be a list of names; left out")
    settings = agent.get("settings")
    if settings is not None and settings not in (USER_SETTINGS, ISOLATED_SETTINGS):
        del agent["settings"]
        warnings.append(
            f"agent.json: settings must be {USER_SETTINGS!r} or {ISOLATED_SETTINGS!r}; left out"
        )
    return agent


def _isolation_warnings(cfg: ConfigSpec, agent: dict[str, Any] | None) -> list[str]:
    """Only the runner can start the agent isolated, and one that does not know
    SIFT_AGENT_SETTINGS runs the agent as before without saying so."""
    if cfg.agent_settings != ISOLATED_SETTINGS:
        return []
    if (agent or {}).get("settings") == ISOLATED_SETTINGS:
        return []
    return [
        "the config asks for isolated agent settings, and the runner did not report "
        "that it started the agent with them"
    ]


def _execute_subprocess_trial(
    suite: SuiteSpec,
    task: TaskSpec,
    cfg: ConfigSpec,
    model: str | None,
    slug: str,
    batch: _Batch,
) -> tuple[Path, RunRecord]:
    start = _begin_trial(suite, task, cfg, model, slug, batch)
    if start.failure:
        return start.failure
    try:
        return _run_subprocess_trial(start)
    except OSError as exc:
        # The trial folder is in reach of the agent, which can leave it in a state sift
        # cannot save into. One such trial must not end the whole run.
        return _write_infra_error(start, f"could not save the trial: {exc}")


def _run_subprocess_trial(start: _TrialStart) -> tuple[Path, RunRecord]:
    suite, task, cfg, model = start.suite, start.task, start.cfg, start.model
    trial_id, run_dir, ws = start.trial_id, start.run_dir, start.ws

    try:
        if not cfg.runner:
            raise InfraError(
                f"Config {cfg.name!r} has no 'runner' and no Python target was supplied"
            )
        try:
            raw_cmd = command_words(cfg.runner)
        except ValueError as exc:
            return _write_infra_error(start, f"Invalid runner command: {exc}")
        if not raw_cmd:
            return _write_infra_error(start, "Invalid runner command: empty command")

        cwd = ws.path if ws is not None else run_dir
        if cfg.sandbox is not None:
            argv = build_sandbox_argv(
                cfg.sandbox,
                mode="runner",
                workspace=cwd,
                run_dir=run_dir,
                cmd=raw_cmd,
            )
        else:
            argv = raw_cmd

        env = _build_runner_env(
            suite,
            task,
            cfg,
            model=model,
            trial_id=trial_id,
            run_dir=run_dir,
            workspace=ws.path if ws is not None else None,
        )
        try:
            proc = run_process(argv, cwd=cwd, env=env, timeout_secs=cfg.timeout_secs)
        except OSError as exc:
            return _write_infra_error(start, f"Failed to execute runner: {exc}")
        finished_at = utc_now_iso()

        if proc.timed_out:
            status = "agent_error"
            error = f"runner timed out after {cfg.timeout_secs}s"
        elif proc.exit_code == 0:
            status = "ok"
            error = None
        elif proc.exit_code == EX_TEMPFAIL:
            status = "infra_error"
            error = proc.stderr.strip()[:500] or "runner exited with EX_TEMPFAIL (75)"
        else:
            status = "agent_error"
            error = proc.stderr.strip()[:500] or f"runner exited with code {proc.exit_code}"

        warnings: list[str] = _overlay_named_warnings(task, cfg, proc.stdout)
        # Before anything is read or written: sift writes these names itself, some only
        # when there is something to keep, so one that is there now is not sift's.
        warnings.extend(_set_aside_found(run_dir, _FILES_ONLY_SIFT_WRITES))
        output_text = proc.stdout
        agent = _read_agent_json(run_dir, warnings)
        # Saved once, as the trial's env_kept_out, with what sift kept out itself.
        dropped_by_runner = (agent.pop("env_kept_out", None) or []) if agent else []
        agent_env, env_kept_out = _agent_env_and_kept_out(env, cfg, dropped_by_runner)
        parser = resolve_parser(cfg.trace_parser, agent)
        if parser != "none" and not (agent or {}).get("model"):
            model_from_output = reported_model(parser, proc.stdout)
            if model_from_output:
                agent = {**(agent or {}), "model": model_from_output}
        loaded = reported_setup(parser, proc.stdout)
        if loaded:
            agent = {**(agent or {}), "loaded": loaded}
        warnings.extend(_isolation_warnings(cfg, agent))

        trace_file = run_dir / "trace.jsonl"
        usage: dict[str, Any] | None = None
        trace_written_by: str | None = None
        if cfg.trace_parser == "none":
            # The config says the runner writes these files. Only the config can say
            # so: with "auto" the program is read from agent.json in this same folder,
            # and an agent that rewrote it got its own trace graded. A link is not a
            # file a runner wrote.
            runner_files = [run_dir / name for name in _FILES_A_PARSER_REPLACES]
            links = [path.name for path in runner_files if path.is_symlink()]
            warnings.extend(_set_aside_found(run_dir, links))
            usage = _read_runner_json(run_dir / "usage.json", warnings)
            if trace_file.is_file():
                trace_written_by = "runner"
        else:
            # What the program printed reaches sift through a pipe. A file in the folder
            # could be the agent's, so it never stands in for the parsed output.
            found = _set_aside_found(run_dir, _FILES_A_PARSER_REPLACES)
            warnings.extend(found)
            if parser == "none":
                if found:
                    warnings.append(
                        "agent.json names no program sift can parse, so this trial has "
                        'no trace from sift. Set trace_parser = "none" in the config if '
                        "the runner writes trace.jsonl and usage.json itself"
                    )
            elif output_text:
                output_text, events, usage, parse_warnings = parse_agent_output(
                    parser, output_text
                )
                warnings.extend(parse_warnings)
                # No event and a warning means the parser could not read the output.
                # Otherwise the file is written even with no event, so "made no tool
                # call" differs from "not recorded".
                if events or not parse_warnings:
                    write_trace_jsonl(trace_file, events)
                    trace_written_by = "sift"

        # In a sandbox the trace holds the sandbox's own paths, which say nothing here.
        if ws is not None and cfg.sandbox is None and trace_file.is_file():
            warnings.extend(outside_workspace(read_trace_jsonl(trace_file), ws.path).warnings())

        program_failed = status == "agent_error" and not proc.timed_out
        cost = _usage_with_numbers_only(usage)[0] or {}
        cost_usd = cost.get("cost_usd") or 0.0
        if program_failed and cfg.max_cost_usd is not None and cost_usd >= cfg.max_cost_usd:
            # The program's own stderr comes first and can fill the 500 characters.
            error = f"stopped at its cost limit: ${cost_usd:.4g} of ${cfg.max_cost_usd:g}"

        # A failed diff capture turns an ok trial into agent_error, and the trajectory
        # records how the trial ended, so the diff has to be captured first.
        ws_meta, status, error = _capture_trial_diff(start, status, error)
        if (
            program_failed
            and not (ws_meta or {}).get("has_diff")
            and _shows_no_model_call(parser, trace_file, usage)
        ):
            status = "infra_error"
            error = f"the agent program failed before any model call: {error}"
        warnings.extend(
            record_trajectory(
                run_dir,
                agent=agent,
                raw_output=proc.stdout,
                succeeded=status == "ok",
                timed_out=proc.timed_out,
                requested_effort=cfg.reasoning_effort,
                requested_model=model,
            )
        )
        summary = trajectory_summary(run_dir)
        if summary:
            # What the runner reported in agent.json wins over what the trajectory says.
            agent = {**summary, **(agent or {})}

        (run_dir / "output.txt").write_text(output_text, encoding="utf-8")
        if output_text != proc.stdout:
            # The trace keeps only what the parser understood. With what the program
            # printed, a later parser can read the trial again.
            (run_dir / "stdout.txt").write_text(proc.stdout, encoding="utf-8")
        if proc.stderr:
            (run_dir / "stderr.txt").write_text(proc.stderr, encoding="utf-8")

        return _finalize_trial(
            start,
            finished_at=finished_at,
            duration_ms=proc.duration_ms,
            status=status,
            exit_code=proc.exit_code,
            timed_out=proc.timed_out,
            error=error,
            usage=usage,
            ws_meta=ws_meta,
            in_sandbox=cfg.sandbox is not None,
            warnings=warnings,
            agent=agent,
            env_kept_out=env_kept_out,
            agent_env=agent_env,
            trace_written_by=trace_written_by,
            trace_parser=parser,
        )
    finally:
        if ws is not None:
            ws.remove()


async def _execute_python_trial(
    suite: SuiteSpec,
    task: TaskSpec,
    cfg: ConfigSpec,
    model: str | None,
    slug: str,
    batch: _Batch,
    target: Callable[[dict[str, Any], TrialContext], Any],
) -> tuple[Path, RunRecord]:
    start = _begin_trial(suite, task, cfg, model, slug, batch)
    return start.failure or await _run_python_trial(start, target)


async def _run_python_trial(
    start: _TrialStart,
    target: Callable[[dict[str, Any], TrialContext], Any],
) -> tuple[Path, RunRecord]:
    task, cfg, model = start.task, start.cfg, start.model
    trial_id, run_dir, ws = start.trial_id, start.run_dir, start.ws
    t0 = start.t0

    artifacts_dir = run_dir / "artifacts"

    try:
        trace_rec = TraceRecorder()
        ctx = TrialContext(
            trial_id=trial_id,
            run_dir=run_dir,
            artifacts_dir=artifacts_dir,
            workspace=ws.path if ws is not None else None,
            config=cfg.to_dict(),
            model=model,
            trace=trace_rec,
        )
        status = "ok"
        error: str | None = None
        timed_out = False
        output_text = ""
        usage: dict[str, Any] | None = None
        events: list[dict[str, Any]] = []
        stderr_text = ""

        try:
            if inspect.iscoroutinefunction(target):
                res = await asyncio.wait_for(target(task.to_dict(), ctx), timeout=cfg.timeout_secs)
            else:
                # asyncio.to_thread cannot cancel a running sync thread; timed-out sync targets
                # are abandoned in the background while the trial is recorded as agent_error.
                res = await asyncio.wait_for(
                    asyncio.to_thread(target, task.to_dict(), ctx),
                    timeout=cfg.timeout_secs,
                )
                if inspect.isawaitable(res):
                    res = await asyncio.wait_for(res, timeout=cfg.timeout_secs)
            if isinstance(res, TargetOutput):
                output_text = res.output
                status, error = res.status, res.error
                if status not in ("ok", "agent_error", "infra_error"):
                    # A status sift does not know must not be graded as a completed trial.
                    error = f"target returned unknown status {status!r}"
                    status = "agent_error"
                usage = res.usage or trace_rec.summary_usage()
                events = list(res.trace) if res.trace else list(trace_rec.events)
                for fname, content in res.artifacts.items():
                    apath = artifacts_dir / fname
                    apath.parent.mkdir(parents=True, exist_ok=True)
                    if isinstance(content, bytes):
                        apath.write_bytes(content)
                    else:
                        apath.write_text(str(content), encoding="utf-8")
            else:
                output_text = str(res)
                events = list(trace_rec.events)
                usage = trace_rec.summary_usage()
        except InfraError as exc:
            status = "infra_error"
            error = str(exc)
            stderr_text = traceback.format_exc()
            events = list(trace_rec.events)
            usage = trace_rec.summary_usage()
        except asyncio.TimeoutError:
            status = "agent_error"
            timed_out = True
            error = f"target timed out after {cfg.timeout_secs}s"
            stderr_text = error
            events = list(trace_rec.events)
            usage = trace_rec.summary_usage()
        # The target is the user's code and can raise anything; one failure must not end the suite.
        except Exception as exc:  # noqa: BLE001
            status = "agent_error"
            error = f"{type(exc).__name__}: {exc}"
            stderr_text = traceback.format_exc()
            events = list(trace_rec.events)
            usage = trace_rec.summary_usage()

        finished_at = utc_now_iso()
        duration_ms = int((time.monotonic() - t0) * 1000)
        # The target gets the folder's path, and so does an agent it starts.
        found_warnings = _set_aside_found(run_dir, (*_FILES_ONLY_SIFT_WRITES, "trace.jsonl"))
        (run_dir / "output.txt").write_text(output_text, encoding="utf-8")
        if stderr_text:
            (run_dir / "stderr.txt").write_text(stderr_text, encoding="utf-8")
        write_trace_jsonl(run_dir / "trace.jsonl", events)

        # The exit code is the target's own outcome, so it is set before a diff error counts.
        exit_code = 0 if status == "ok" else (EX_TEMPFAIL if status == "infra_error" else 1)
        ws_meta, status, error = _capture_trial_diff(start, status, error)
        return _finalize_trial(
            start,
            finished_at=finished_at,
            duration_ms=duration_ms,
            status=status,
            exit_code=exit_code,
            timed_out=timed_out,
            error=error,
            usage=usage,
            ws_meta=ws_meta,
            # A Python target is started by the caller's own code, which sift cannot isolate.
            in_sandbox=False,
            warnings=[*found_warnings, *_isolation_warnings(cfg, None)],
            trace_written_by="sift",
        )
    finally:
        if ws is not None:
            ws.remove()


def run_suite(
    suite_dir: Path | str,
    *,
    config: str | None = None,
    configs: Sequence[str] | None = None,
    tasks: Sequence[str] | None = None,
    models: Sequence[str] | None = None,
    n: int | None = None,
    jobs: int = 1,
    grade: str | None = None,
    runs_dir: Path | str | None = None,
    target: Callable[[dict[str, Any], TrialContext], Any] | None = None,
    on_progress: Callable[[int, int, RunRecord | None], None] | None = None,
    experiment: str | None = None,
    name: str | None = None,
    max_cost_usd: float | None = None,
    add_task: TaskSpec | None = None,
) -> RunSummary:
    """Run every scheduled trial and return a summary.

    Every trial started by one call gets the same ``batch_id``, and ``experiment``
    when one is given: a name for the work that can span several calls. ``name`` is a
    label for this call's batch alone, which can be changed later.

    With ``max_cost_usd`` no trial starts that could bring this call's trials above that
    many US dollars, counting each running trial at its config's own ``max_cost_usd``.

    ``add_task`` is run as if the eval had it, for a task that is only proposed.

    ``on_progress(done, total, record)`` is called once before the first trial,
    with ``done`` 0 and ``record`` None, and once after each trial finishes.
    """
    if config is not None and configs is not None:
        raise ValueError("Pass either 'config' or 'configs', not both")
    if max_cost_usd is not None and target is not None:
        raise ValueError("a Python target spends outside sift, so max_cost_usd cannot limit it")
    if max_cost_usd is not None and not 0 < max_cost_usd < math.inf:
        raise ValueError(f"max_cost_usd must be a number above 0, not {max_cost_usd}")
    # Before anything is loaded or run: a refused name must not cost a trial.
    batch_label = checked_name(name or "")
    suite = load_suite(
        Path(suite_dir),
        runs_dir_override=Path(runs_dir) if runs_dir is not None else None,
    )
    if add_task is not None:
        suite = replace(suite, tasks={**suite.tasks, add_task.name: add_task})
    for name in tasks or ():
        if name not in suite.tasks:
            raise UnknownNameError(f"Unknown task {name!r} in suite {suite.name!r}")
    selected_tasks = (
        [suite.tasks[t] for t in tasks] if tasks else list(suite.tasks.values())
    )
    cfg_names = (
        [config]
        if config is not None
        else (list(configs) if configs else [suite.default_config])
    )
    selected_configs: list[ConfigSpec] = []
    for cname in cfg_names:
        if cname in suite.configs:
            selected_configs.append(suite.configs[cname])
        elif target is not None:
            selected_configs.append(ConfigSpec(name=cname))
        else:
            raise UnknownNameError(f"Unknown config {cname!r} in suite {suite.name!r}")
    refuse_configs_without_a_limit(max_cost_usd, selected_configs)
    spending = SpendingLimit(max_cost_usd)

    pairs: list[tuple[ConfigSpec, str | None, str]] = []
    for cfg in selected_configs:
        if models:
            for m in models:
                pairs.append((cfg, m, make_config_slug(cfg.name, cfg.model, m)))
        else:
            pairs.append((cfg, cfg.model, cfg.name))

    grader = None
    if grade is not None:
        gname = suite.default_grader if grade == "" else grade
        if gname not in suite.graders:
            raise UnknownNameError(f"Unknown grader {gname!r} in suite {suite.name!r}")
        grader = suite.graders[gname]
    # Without --grade the trials are most likely graded by the eval's default grader later.
    grader_to_warn_about = grader or suite.graders.get(suite.default_grader)

    # A batch id has the same shape as a trial id: a UTC timestamp and a random suffix.
    batch_id = make_trial_id()
    experiment = (experiment or "").strip() or None
    schedule = _build_schedule(suite, selected_tasks, pairs, n=n, experiment=experiment)
    suite_root = suite.runs_dir / suite.name
    if not schedule:
        # No trial will carry this batch's id, so there is nothing to name.
        batch_label = None
    elif batch_label is not None:
        save_batch_name(suite_root, batch_id, batch_label)
    versions_warning = None
    # Not for a proposed task, which is not part of the eval.
    if schedule and add_task is None:
        try:
            store_versions(suite, selected_tasks, "hand edit")
        except (OSError, ValueError) as exc:
            versions_warning = f"the eval's files could not be kept for this version: {exc}"
    progress = RunProgress(
        suite_root,
        batch_id,
        planned=_planned_cells(schedule),
        jobs=max(1, jobs),
        grader=grader.name if grader else None,
        eval_hashes=hash_eval(suite, selected_tasks) if schedule else {},
    )
    batch = _Batch(batch_id, experiment, progress)
    results: list[tuple[Path, RunRecord]] = []
    graded_count = 0
    finished = 0

    def _notify(rec: RunRecord | None) -> None:
        nonlocal finished
        if rec is not None:
            finished += 1
        if on_progress is not None:
            on_progress(finished, len(schedule), rec)

    def _maybe_grade(rdir: Path, rec: RunRecord, task: TaskSpec, cfg: ConfigSpec) -> int:
        if grader is None or rec.status == "infra_error":
            return 0
        grade_run(
            rdir,
            rec,
            task,
            grader,
            sandbox=cfg.sandbox,
            passthrough_env=cfg.passthrough_env,
            config_env=cfg.env,
            suite_dir=suite.root_dir,
        )
        return 1

    def _run_if_affordable(
        task: TaskSpec, cfg: ConfigSpec, model: str | None, slug: str
    ) -> tuple[Path, RunRecord] | None:
        if not spending.reserve(cfg.max_cost_usd):
            return None
        cost = None
        try:
            rdir, rec = _execute_subprocess_trial(suite, task, cfg, model, slug, batch)
            cost = (rec.usage or {}).get("cost_usd")
            return rdir, rec
        finally:
            spending.settle(cfg.max_cost_usd, cost)

    with progress:
        _notify(None)
        if target is not None:

            async def _run_all_async() -> list[tuple[Path, RunRecord, TaskSpec, ConfigSpec]]:
                sem = asyncio.Semaphore(max(1, jobs))

                async def _wrapped(item: tuple[TaskSpec, ConfigSpec, str | None, str]):
                    task, cfg, model, slug = item
                    async with sem:
                        rdir, rec = await _execute_python_trial(
                            suite, task, cfg, model, slug, batch, target
                        )
                        _notify(rec)
                        return rdir, rec, task, cfg

                return list(await asyncio.gather(*(_wrapped(it) for it in schedule)))

            done_items = asyncio.run(_run_all_async())
            for rdir, rec, task, cfg in done_items:
                results.append((rdir, rec))
                graded_count += _maybe_grade(rdir, rec, task, cfg)
        elif jobs <= 1:
            for task, cfg, model, slug in schedule:
                trial = _run_if_affordable(task, cfg, model, slug)
                if trial is None:
                    continue
                rdir, rec = trial
                results.append((rdir, rec))
                graded_count += _maybe_grade(rdir, rec, task, cfg)
                _notify(rec)
        else:
            with worker_pool(jobs) as pool:
                fut_map = {
                    pool.submit(_run_if_affordable, task, cfg, model, slug): (task, cfg)
                    for task, cfg, model, slug in schedule
                }
                for fut in as_they_end(fut_map):
                    task, cfg = fut_map[fut]
                    trial = fut.result()
                    if trial is None:
                        continue
                    rdir, rec = trial
                    results.append((rdir, rec))
                    graded_count += _maybe_grade(rdir, rec, task, cfg)
                    _notify(rec)

    ok_c = sum(1 for _, r in results if r.status == "ok")
    ae_c = sum(1 for _, r in results if r.status == "agent_error")
    ie_c = sum(1 for _, r in results if r.status == "infra_error")
    not_started = len(schedule) - len(results)
    return RunSummary(
        executed=len(results),
        ok=ok_c,
        agent_error=ae_c,
        infra_error=ie_c,
        graded=graded_count,
        runs=results,
        batch_id=batch.batch_id,
        batch_name=batch_label,
        not_started=not_started,
        warnings=[
            warning
            for warning in [
                f"{not_started} trial(s) were not started, because they could have brought "
                f"this call above its cost limit of ${max_cost_usd:g}"
                if not_started
                else None,
                _unsandboxed_overlay_warning(
                    suite.root_dir,
                    selected_tasks,
                    selected_configs,
                    suite.graders.get(grade or suite.default_grader),
                ),
                _workspace_location_warning(suite.root_dir, selected_tasks, selected_configs),
                progress.warning,
                versions_warning,
                _worked_outside_warning(results),
                _cut_off_warning(results),
                sift_tools_warning(results),
                checks_outside_sandbox_warning(grader_to_warn_about, selected_configs)
                if grader_to_warn_about is not None
                else None,
            ]
            if warning
        ],
    )
