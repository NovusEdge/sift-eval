# `sift` Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build `sift` (`sift-eval` package, `sift_eval` module, `sift` CLI), a zero-dependency Python 3.11+ contract-first evaluation framework with immutable disk runs, workspace diff isolation, deterministic and anti-cheat checks, trajectory invariants, System-1 decision model grading (Vertex AI, local Ollama, generic System-One), combinatorial `pass@k`/`pass^k` metrics, CI gating, and portable sandbox/runner snippets.

**Architecture:** All execution paths (subprocess CLI coding agents and in-process Python agent loops) write one canonical immutable run directory (`run.json`, `output.txt`, `trace.jsonl`, `diff.patch`). Grading is completely decoupled (`sift grade` / `--regrade`), always materializing workspace checks from the verified baseline tree + `diff.patch` so live and regraded workspaces are identical. Checkers emit four explicit verdicts (`pass`, `fail`, `uncertain`, `error`), and reporting separates `agent_error` (counted in pass-rate denominator) from `infra_error` (excluded).

**Tech Stack:** Python 3.11+ stdlib only for core (`tomllib`, `urllib.request`, `subprocess`, `dataclasses`, `concurrent.futures`, `asyncio`, `hashlib`, `math`, `argparse`), `pytest` dev dependency run via `uv run pytest`, POSIX/Bash for portable starter snippets.

**Spec:** `docs/superpowers/specs/2026-12-21-sift-design.md`

## Global Constraints

- Distribution name: `sift-eval`, Python import module: `sift_eval`, CLI entrypoint: `sift = "sift_eval.cli:main"`.
- Zero mandatory third-party runtime dependencies; Python 3.11+ stdlib only in `src/sift_eval/`. `pytest` is dev-only (`uv run pytest`).
- Authoring formats: TOML only for `eval.toml`, `tasks/*.toml`, `configs/*.toml`, `graders/*.toml`, plus JSONL for `tasks/*.jsonl`. Machine-written outputs in `runs/` and `grades/` are plain JSON/JSONL.
- Atomic persistence: `run.json` and `grade.json` are always written LAST via same-directory temp file + `os.replace`.
- Three explicit run statuses: `ok` (exit `0`), `agent_error` (timeout or non-zero exit != `75`, or non-`InfraError` Python exception), `infra_error` (exit `75` / `EX_TEMPFAIL`, pre-run workspace/sandbox failure, or `sift_eval.InfraError`).
- `diff.patch` and `changed_files` are captured on BOTH `ok` and `agent_error` runs.
- Workspace isolation: copy fixture whole (excluding `.git` only), write `ignore_globs` to `.git/info/exclude` before baseline commit, record `baseline_tree_sha = git rev-parse HEAD^{tree}`. Always materialize grading workspaces through the exact same baseline-verify + `git apply` + `overlay` path.
- `diff_truncated = true` grades `fail` (agent violation, counted in denominator), NOT `error`.
- Four explicit active check verdicts: `pass`, `fail`, `uncertain`, `error` (plus `skipped` after a `required = true` failure/error).
- Grade precedence: `run.status == "agent_error"` ALWAYS grades `fail` (preserving checker errors inside `checks[]` and `grade.checker_errors`); else for `ok` runs: `error` > `fail` > `uncertain` > `pass`.
- Complete `grader_hash`: SHA-256 over resolved `grader.json`, `sift_eval.__version__`, every local `exec` script's SHA-256, and sorted task `overlay` file SHA-256 manifest.
- Subprocess timeout cleanup: EVERY subprocess (runners AND subprocess checkers) launches with `start_new_session=True`, sends `SIGTERM` to the whole process group on timeout, waits 5s grace, then `SIGKILL`.
- `CheckResult.score` is strictly a quality/pass score in `[0.0, 1.0]`; decision-model confidence lives in `metrics["min_confidence"]` and per-question `details`.
- `decision_model` presets: `vertex` (`input` field, `global`/`us`/`eu` hosts, `gcloud auth print-access-token` cached 45 min or `access_token_env`, `X-Goog-User-Project`, `prompt_feedback.block_reason` -> `error`), `ollama` (`state` field, `http://localhost:11434/v1/systemone`, no auth), `system_one` (`state` field, explicit `endpoint`, optional `api_key_env`). `score` requires `len(criteria) >= 2` and normalizes onto `[0.0, 1.0]` via `score / (len(criteria) - 1)`.
- Suite pass rate is the unweighted mean of per-task pass rates (pooled trial rate also displayed). `--max-regression` defaults to `0.05` and `--min-regression-trials` defaults to `3`.
- All tests run completely offline with zero real LLM API calls or external network requests.

## File Structure

- `pyproject.toml`, `.gitignore`: package metadata (`sift-eval`), `uv` dev group (`pytest`), ignores.
- `src/sift_eval/__init__.py`: `__version__` and public Python API exports.
- `src/sift_eval/models.py`: dataclasses, constants (`SCHEMA_VERSION`, `EX_TEMPFAIL`), `InfraError`, `TraceRecorder`, `TrialContext`, `TargetOutput`, `RunRecord`, `CheckResult`, `GradeRecord`.
- `src/sift_eval/proc.py`: process-group subprocess execution (`SIGTERM` -> grace -> `SIGKILL`) and sandbox argv builder.
- `src/sift_eval/store.py`: TOML/JSONL suite loading, path resolution, slug/trial-id generation, atomic JSON/JSONL persistence, run/grade discovery, and complete `grader_hash`.
- `src/sift_eval/workspace.py`: copy-on-write whole-fixture baseline provisioning, `baseline_tree_sha`, `diff.patch` + `changed_files` capture, verified re-materialization with `overlay`.
- `src/sift_eval/checkers/`: built-in checkers (`diff_guard.py`, `test_truth.py`, `command.py`, `output.py`, `trajectory.py`, `decision_model.py`, registry in `__init__.py`).
- `src/sift_eval/adapters/`: `pydantic_ai.py` (duck-typed result conversion) and `trace_parsers.py` (best-effort `pi`/`claude`/`codex` JSONL parsers).
- `src/sift_eval/grader.py`: ordered check pipeline, short-circuiting, `exec` checker bridge, shared workspace materialization per grade, 4-state combination, stale detection, parallel grading.
- `src/sift_eval/runner.py`: subprocess runner, sandbox wrapper wiring, exit-75/`agent_error` handling, `-n` round-robin scheduler, Python in-process `run_suite`.
- `src/sift_eval/metrics.py`: exact combinatorial `pass@k`/`pass^k`, CPST, latency percentiles, report formatting (ASCII/Markdown/JSON), baseline diff, CI gate evaluation.
- `src/sift_eval/cli.py`: `sift init | run | grade | report | gate | inspect`.
- `snippets/`: portable `sandboxes/{docker.sh,nix-develop.sh}`, `runners/run-{pi,claude,codex}.sh`, `templates/{coding-agent,python-agent}/`.
- `tests/`: offline unit + E2E test suite covering every module and spec requirement.

---

### Task 1: Package Scaffolding, Core Data Models & Process-Group Subprocess Runner

**Files:**
- Create: `pyproject.toml`
- Create: `.gitignore`
- Create: `src/sift_eval/__init__.py`
- Create: `src/sift_eval/models.py`
- Create: `src/sift_eval/proc.py`
- Test: `tests/test_models_proc.py`

**Interfaces:**
- Consumes: Python 3.11+ stdlib only.
- Produces:
  - `sift_eval.__version__: str`
  - `sift_eval.models`: `SCHEMA_VERSION`, `EX_TEMPFAIL`, `DEFAULT_IGNORE_GLOBS`, `InfraError`, `TaskSpec`, `ConfigSpec`, `CheckSpec`, `GraderSpec`, `SuiteSpec`, `TraceRecorder`, `TargetOutput`, `TrialContext`, `RunRecord` (`.to_dict()`, `.from_dict()`), `CheckResult` (`.to_dict()`, `.from_dict()`), `GradeRecord` (`.to_dict()`, `.from_dict()`)
  - `sift_eval.proc`: `ProcResult`, `run_process(argv, *, cwd, env=None, timeout_secs=300, stdin_text=None, grace_secs=5.0) -> ProcResult`, `build_sandbox_argv(sandbox, *, mode, workspace, run_dir, cmd) -> list[str]`

- [ ] **Step 1: Create `pyproject.toml`, `.gitignore`, and minimal `src/sift_eval/__init__.py`**

Create `pyproject.toml`:

```toml
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
name = "sift-eval"
version = "0.1.0"
description = "Portable, contract-first AI and agent evaluation framework"
requires-python = ">=3.11"
dependencies = []

[project.scripts]
sift = "sift_eval.cli:main"

[dependency-groups]
dev = ["pytest>=8.0"]

[tool.hatch.build.targets.wheel]
packages = ["src/sift_eval"]

[tool.pytest.ini_options]
testpaths = ["tests"]
```

Create `.gitignore`:

```gitignore
__pycache__/
*.py[cod]
.venv/
.pytest_cache/
dist/
build/
*.egg-info/
.superpowers/
.pi/
```

Create `src/sift_eval/__init__.py`:

```python
"""sift-eval: portable, contract-first AI and agent evaluation framework."""

__version__ = "0.1.0"
```

- [ ] **Step 2: Write the failing tests in `tests/test_models_proc.py`**

```python
import os
import sys
import time
from pathlib import Path

from sift_eval.models import (
    EX_TEMPFAIL,
    SCHEMA_VERSION,
    CheckResult,
    GradeRecord,
    InfraError,
    RunRecord,
    TraceRecorder,
)
from sift_eval.proc import build_sandbox_argv, run_process


def test_run_and_grade_record_roundtrip():
    run = RunRecord(
        schema_version=SCHEMA_VERSION,
        suite="demo",
        task="t1",
        config="default",
        config_slug="default",
        model="m1",
        trial_id="20261221T120000Z-abcdef",
        started_at="2026-12-21T12:00:00Z",
        finished_at="2026-12-21T12:00:05Z",
        duration_ms=5000,
        status="ok",
        exit_code=0,
        timed_out=False,
        error=None,
        usage={"input_tokens": 100, "output_tokens": 50, "cost_usd": 0.01},
        workspace={
            "source": "../fx",
            "baseline_tree_sha": "abc123",
            "changed_files": {"added": [], "modified": ["a.py"], "deleted": []},
            "has_diff": True,
            "diff_truncated": False,
        },
        task_snapshot={"name": "t1"},
        config_snapshot={"name": "default"},
        warnings=[],
    )
    restored = RunRecord.from_dict(run.to_dict())
    assert restored == run

    check = CheckResult(
        name="tests",
        type="test_truth",
        layer="outcome",
        verdict="pass",
        score=1.0,
        metrics={"passed": 4, "skipped": 0},
        notes="4 passed",
        details={"raw": "ok"},
    )
    grade = GradeRecord(
        schema_version=SCHEMA_VERSION,
        grader="default",
        grader_hash="deadbeef",
        hash_inputs={"version": "0.1.0"},
        verdict="pass",
        graded_at="2026-12-21T12:00:06Z",
        run_status="ok",
        checks=[check],
        checker_errors=[],
    )
    assert GradeRecord.from_dict(grade.to_dict()) == grade
    assert EX_TEMPFAIL == 75
    assert issubclass(InfraError, Exception)


def test_trace_recorder_events_and_usage_summary():
    rec = TraceRecorder()
    rec.message("user", "hello", turn=1)
    rec.tool_call("c1", "lookup", {"id": 1}, turn=1)
    rec.tool_result("c1", "lookup", {"ok": True}, is_error=False, ms=12, turn=1)
    rec.usage(model="m1", input_tokens=10, output_tokens=5, cost_usd=0.002)
    rec.usage(model="m1", input_tokens=20, output_tokens=7, cost_usd=0.003)

    assert len(rec.events) == 5
    assert rec.events[1]["type"] == "tool_call"
    assert rec.summary_usage() == {
        "input_tokens": 30,
        "output_tokens": 12,
        "cost_usd": 0.005,
    }


def test_run_process_kills_entire_process_group_on_timeout(tmp_path: Path):
    pid_file = tmp_path / "child.pid"
    script = (
        "import pathlib, subprocess, sys, time\n"
        f"p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
        f"pathlib.Path({str(pid_file)!r}).write_text(str(p.pid))\n"
        "time.sleep(60)\n"
    )
    res = run_process(
        [sys.executable, "-c", script],
        cwd=tmp_path,
        timeout_secs=0.4,
        grace_secs=0.2,
    )
    assert res.timed_out is True
    assert res.exit_code != 0
    child_pid = int(pid_file.read_text().strip())
    # Give kernel a brief moment to reap the killed child process
    deadline = time.monotonic() + 1.0
    alive = True
    while time.monotonic() < deadline:
        try:
            os.kill(child_pid, 0)
        except ProcessLookupError:
            alive = False
            break
        time.sleep(0.05)
    assert alive is False


def test_build_sandbox_argv():
    argv = build_sandbox_argv(
        Path("/tmp/docker.sh"),
        mode="checker",
        workspace=Path("/tmp/ws"),
        run_dir=Path("/tmp/run"),
        cmd=["pytest", "-q"],
    )
    assert argv == [
        "/tmp/docker.sh",
        "--mode",
        "checker",
        "--workspace",
        "/tmp/ws",
        "--run-dir",
        "/tmp/run",
        "--",
        "pytest",
        "-q",
    ]
```

- [ ] **Step 3: Run tests to verify they fail**

Run: `uv run pytest tests/test_models_proc.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'sift_eval.models'`

- [ ] **Step 4: Implement `src/sift_eval/models.py` and `src/sift_eval/proc.py`**

Create `src/sift_eval/models.py`:

```python
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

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

VALID_RUN_STATUSES = frozenset({"ok", "agent_error", "infra_error"})
VALID_VERDICTS = frozenset({"pass", "fail", "uncertain", "error", "skipped"})
VALID_LAYERS = frozenset({"outcome", "behavior", "runtime"})


class InfraError(Exception):
    """Raised by Python targets or setup steps to mark a trial as infra_error."""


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
    sandbox: Path | None = None
    trace_parser: str = "none"
    timeout_secs: float = 300.0
    max_diff_bytes: int = DEFAULT_MAX_DIFF_BYTES
    inherit_env: bool = True
    passthrough_env: tuple[str, ...] = ()
    ignore_globs: tuple[str, ...] = DEFAULT_IGNORE_GLOBS
    env: dict[str, str] = field(default_factory=dict)
    source_path: Path | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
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
            "env": dict(self.env),
        }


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

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "type": self.type,
            "layer": self.layer,
            "required": self.required,
            "needs_workspace": self.needs_workspace,
            "use_sandbox": self.use_sandbox,
            "timeout_secs": self.timeout_secs,
            "config": self.config,
        }


@dataclass(frozen=True)
class GraderSpec:
    name: str
    checks: tuple[CheckSpec, ...] = ()
    source_path: Path | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "checks": [c.to_dict() for c in self.checks],
        }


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


class TraceRecorder:
    """In-memory recorder emitting canonical 4-event trace.jsonl dicts."""

    def __init__(self) -> None:
        self.events: list[dict[str, Any]] = []

    def message(self, role: str, content: Any, *, turn: int = 1) -> None:
        self.events.append(
            {"type": "message", "role": role, "content": content, "turn": turn}
        )

    def tool_call(
        self, call_id: str, name: str, args: dict[str, Any], *, turn: int = 1
    ) -> None:
        self.events.append(
            {
                "type": "tool_call",
                "id": call_id,
                "name": name,
                "args": args,
                "turn": turn,
            }
        )

    def tool_result(
        self,
        call_id: str,
        name: str,
        output: Any,
        *,
        is_error: bool = False,
        ms: int | None = None,
        turn: int = 1,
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
        self.events.append(event)

    def usage(
        self,
        *,
        model: str | None = None,
        input_tokens: int = 0,
        output_tokens: int = 0,
        cost_usd: float | None = None,
    ) -> None:
        event: dict[str, Any] = {
            "type": "usage",
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
        }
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

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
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
            schema_version=int(data.get("schema_version", SCHEMA_VERSION)),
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

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "type": self.type,
            "layer": self.layer,
            "verdict": self.verdict,
            "score": self.score,
            "metrics": dict(self.metrics),
            "notes": self.notes,
            "details": dict(self.details),
        }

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

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "grader": self.grader,
            "grader_hash": self.grader_hash,
            "hash_inputs": dict(self.hash_inputs),
            "verdict": self.verdict,
            "graded_at": self.graded_at,
            "run_status": self.run_status,
            "checks": [c.to_dict() for c in self.checks],
            "checker_errors": list(self.checker_errors),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> GradeRecord:
        return cls(
            schema_version=int(data.get("schema_version", SCHEMA_VERSION)),
            grader=str(data["grader"]),
            grader_hash=str(data["grader_hash"]),
            hash_inputs=dict(data.get("hash_inputs", {})),
            verdict=str(data["verdict"]),
            graded_at=str(data["graded_at"]),
            run_status=str(data["run_status"]),
            checks=[CheckResult.from_dict(c) for c in data.get("checks", [])],
            checker_errors=list(data.get("checker_errors", [])),
        )
```

Create `src/sift_eval/proc.py`:

```python
from __future__ import annotations

import os
import signal
import subprocess
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ProcResult:
    exit_code: int
    stdout: str
    stderr: str
    timed_out: bool
    duration_ms: int


def build_sandbox_argv(
    sandbox: Path,
    *,
    mode: str,
    workspace: Path,
    run_dir: Path,
    cmd: Sequence[str],
) -> list[str]:
    return [
        str(sandbox),
        "--mode",
        mode,
        "--workspace",
        str(workspace),
        "--run-dir",
        str(run_dir),
        "--",
        *cmd,
    ]


def _kill_process_group(pid: int, sig: int) -> None:
    try:
        os.killpg(pid, sig)
    except ProcessLookupError:
        pass
    except PermissionError:
        try:
            os.kill(pid, sig)
        except ProcessLookupError:
            pass


def run_process(
    argv: Sequence[str],
    *,
    cwd: Path,
    env: Mapping[str, str] | None = None,
    timeout_secs: float = 300.0,
    stdin_text: str | None = None,
    grace_secs: float = 5.0,
) -> ProcResult:
    """Run argv in a new session; on timeout send SIGTERM -> grace -> SIGKILL to process group."""
    started = time.monotonic()
    proc = subprocess.Popen(
        list(argv),
        cwd=str(cwd),
        env=dict(env) if env is not None else None,
        stdin=subprocess.PIPE if stdin_text is not None else subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        start_new_session=True,
    )
    timed_out = False
    try:
        stdout, stderr = proc.communicate(input=stdin_text, timeout=timeout_secs)
    except subprocess.TimeoutExpired:
        timed_out = True
        _kill_process_group(proc.pid, signal.SIGTERM)
        try:
            stdout, stderr = proc.communicate(timeout=grace_secs)
        except subprocess.TimeoutExpired:
            _kill_process_group(proc.pid, signal.SIGKILL)
            stdout, stderr = proc.communicate()

    duration_ms = int((time.monotonic() - started) * 1000)
    exit_code = proc.returncode if proc.returncode is not None else -1
    return ProcResult(
        exit_code=exit_code,
        stdout=stdout or "",
        stderr=stderr or "",
        timed_out=timed_out,
        duration_ms=duration_ms,
    )
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `uv run pytest tests/test_models_proc.py -v`
Expected: PASS (4 passed)

- [ ] **Step 6: Commit**

```bash
git add pyproject.toml .gitignore src/sift_eval/__init__.py src/sift_eval/models.py src/sift_eval/proc.py tests/test_models_proc.py
git commit -m "feat: scaffold sift-eval package, core models, and process-group subprocess runner"
```

---

### Task 2: Store, Suite Loaders (TOML/JSONL), Atomic Persistence & Complete `grader_hash`

**Files:**
- Create: `src/sift_eval/store.py`
- Test: `tests/test_store.py`

**Interfaces:**
- Consumes: `sift_eval.__version__`, `sift_eval.models` (`CheckSpec`, `ConfigSpec`, `DEFAULT_IGNORE_GLOBS`, `DEFAULT_MAX_DIFF_BYTES`, `GradeRecord`, `GraderSpec`, `RunRecord`, `SuiteSpec`, `TaskSpec`)
- Produces (`sift_eval.store`):
  - `load_suite(suite_dir: Path, *, runs_dir_override: Path | None = None) -> SuiteSpec`
  - `slugify_model(model: str) -> str`
  - `make_config_slug(config_name: str, default_model: str | None, model_override: str | None) -> str`
  - `make_trial_id() -> str`
  - `atomic_write_json(path: Path, data: dict[str, Any]) -> None`
  - `write_trace_jsonl(path: Path, events: Sequence[dict[str, Any]]) -> None`
  - `read_trace_jsonl(path: Path) -> list[dict[str, Any]]`
  - `run_dir_for(runs_dir: Path, suite: str, task: str, config_slug: str, trial_id: str) -> Path`
  - `discover_runs(runs_dir: Path, suite: str, *, tasks: Sequence[str] | None = None, configs: Sequence[str] | None = None) -> tuple[list[tuple[Path, RunRecord]], int]`
  - `read_grade(run_dir: Path, grader_name: str) -> GradeRecord | None`
  - `write_grade(run_dir: Path, grader_spec: GraderSpec, grade: GradeRecord) -> Path`
  - `compute_grader_hash(grader: GraderSpec, *, task_overlay: Path | None = None, version: str | None = None) -> tuple[str, dict[str, Any]]`

- [ ] **Step 1: Write the failing tests in `tests/test_store.py`**

```python
import json
from pathlib import Path

import pytest

from sift_eval.models import SCHEMA_VERSION, CheckResult, GradeRecord, RunRecord
from sift_eval.store import (
    atomic_write_json,
    compute_grader_hash,
    discover_runs,
    load_suite,
    make_config_slug,
    make_trial_id,
    read_grade,
    read_trace_jsonl,
    run_dir_for,
    write_grade,
    write_trace_jsonl,
)


def _create_sample_suite(root: Path) -> Path:
    (root / "tasks").mkdir(parents=True)
    (root / "configs").mkdir()
    (root / "graders").mkdir()
    (root / "checkers").mkdir()
    (root / "overlays" / "t1").mkdir(parents=True)

    (root / "overlays" / "t1" / "test_hidden.py").write_text("assert True\n")
    checker_script = root / "checkers" / "custom.sh"
    checker_script.write_text("#!/bin/sh\necho ok\n")

    (root / "eval.toml").write_text(
        'name = "demo"\ndescription = "desc"\ndefault_config = "base"\ndefault_grader = "default"\n'
    )
    (root / "tasks" / "t1.toml").write_text(
        'name = "t1"\nprompt = "fix bug"\noverlay = "../overlays/t1"\ntags = ["reg"]\n'
    )
    (root / "tasks" / "bulk.jsonl").write_text(
        json.dumps({"name": "t2", "prompt": "p2", "expected": {"action": "ok"}}) + "\n"
    )
    (root / "configs" / "base.toml").write_text(
        'name = "base"\nrunner = "../run.sh"\nmodel = "anthropic/claude-sonnet-5-5"\n'
    )
    (root / "graders" / "default.toml").write_text(
        'name = "default"\n\n'
        '[[checks]]\nname = "c1"\ntype = "exec"\ncmd = "../checkers/custom.sh"\n'
    )
    return root


def test_load_suite_resolves_toml_jsonl_and_paths(tmp_path: Path):
    suite_dir = _create_sample_suite(tmp_path / "evals")
    suite = load_suite(suite_dir)
    assert suite.name == "demo"
    assert set(suite.tasks.keys()) == {"t1", "t2"}
    assert suite.tasks["t1"].overlay == (suite_dir / "overlays" / "t1").resolve()
    assert suite.tasks["t2"].expected == {"action": "ok"}
    assert suite.configs["base"].model == "anthropic/claude-sonnet-5-5"
    assert suite.graders["default"].checks[0].config["cmd"] == str(
        (suite_dir / "checkers" / "custom.sh").resolve()
    )


def test_load_suite_rejects_duplicate_task_names(tmp_path: Path):
    suite_dir = _create_sample_suite(tmp_path / "evals")
    (suite_dir / "tasks" / "dup.toml").write_text('name = "t1"\nprompt = "dup"\n')
    with pytest.raises(ValueError, match="Duplicate task"):
        load_suite(suite_dir)


def test_grader_hash_invalidates_on_script_overlay_spec_and_version(tmp_path: Path):
    suite_dir = _create_sample_suite(tmp_path / "evals")
    suite = load_suite(suite_dir)
    grader = suite.graders["default"]
    overlay = suite.tasks["t1"].overlay

    h1, inputs1 = compute_grader_hash(grader, task_overlay=overlay, version="0.1.0")
    assert "exec_scripts" in inputs1 and "overlay_files" in inputs1

    # Editing exec script changes hash
    (suite_dir / "checkers" / "custom.sh").write_text("#!/bin/sh\necho changed\n")
    h2, _ = compute_grader_hash(grader, task_overlay=overlay, version="0.1.0")
    assert h2 != h1

    # Editing overlay file changes hash
    (suite_dir / "overlays" / "t1" / "test_hidden.py").write_text("assert 1 == 1\n")
    h3, _ = compute_grader_hash(grader, task_overlay=overlay, version="0.1.0")
    assert h3 != h2

    # Changing version changes hash
    h4, _ = compute_grader_hash(grader, task_overlay=overlay, version="0.2.0")
    assert h4 != h3


def test_discover_runs_ignores_incomplete_dirs_and_writes_grades_atomically(tmp_path: Path):
    suite_dir = _create_sample_suite(tmp_path / "evals")
    suite = load_suite(suite_dir)
    slug = make_config_slug("base", "m1", "anthropic/claude-sonnet-5-5")
    assert slug == "base@anthropic_claude-sonnet-5-5"

    tid = make_trial_id()
    rdir = run_dir_for(suite.runs_dir, suite.name, "t1", slug, tid)
    rdir.mkdir(parents=True)
    run = RunRecord(
        schema_version=SCHEMA_VERSION,
        suite=suite.name,
        task="t1",
        config="base",
        config_slug=slug,
        model="anthropic/claude-sonnet-5-5",
        trial_id=tid,
        started_at="2026-12-21T00:00:00Z",
        finished_at="2026-12-21T00:00:01Z",
        duration_ms=1000,
        status="ok",
        exit_code=0,
        timed_out=False,
        error=None,
        usage=None,
        workspace=None,
        task_snapshot={"name": "t1"},
        config_snapshot={"name": "base"},
    )
    atomic_write_json(rdir / "run.json", run.to_dict())
    write_trace_jsonl(rdir / "trace.jsonl", [{"type": "message", "role": "user", "content": "hi", "turn": 1}])
    assert len(read_trace_jsonl(rdir / "trace.jsonl")) == 1

    # Incomplete directory (no run.json)
    inc = run_dir_for(suite.runs_dir, suite.name, "t1", slug, "20261221T000002Z-000000")
    inc.mkdir(parents=True)
    (inc / "output.txt").write_text("partial")

    found, incomplete = discover_runs(suite.runs_dir, suite.name)
    assert len(found) == 1
    assert incomplete == 1
    assert found[0][1].trial_id == tid

    grade = GradeRecord(
        schema_version=SCHEMA_VERSION,
        grader="default",
        grader_hash="h1",
        hash_inputs={},
        verdict="pass",
        graded_at="2026-12-21T00:00:05Z",
        run_status="ok",
        checks=[CheckResult(name="c1", type="exec", layer="outcome", verdict="pass")],
    )
    write_grade(rdir, suite.graders["default"], grade)
    loaded = read_grade(rdir, "default")
    assert loaded == grade
    assert (rdir / "grades" / "default" / "grader.json").exists()
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/test_store.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'sift_eval.store'`

- [ ] **Step 3: Implement `src/sift_eval/store.py`**

```python
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import tempfile
import tomllib
from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sift_eval import __version__
from sift_eval.models import (
    DEFAULT_IGNORE_GLOBS,
    DEFAULT_MAX_DIFF_BYTES,
    CheckSpec,
    ConfigSpec,
    GradeRecord,
    GraderSpec,
    RunRecord,
    SuiteSpec,
    TaskSpec,
)

_NAME_RE = re.compile(r"^[A-Za-z0-9._-]+$")
_DEFAULT_LAYERS: dict[str, str] = {
    "diff_guard": "behavior",
    "test_truth": "outcome",
    "command": "outcome",
    "exec": "outcome",
    "trajectory": "behavior",
    "output": "outcome",
    "decision_model": "outcome",
}
_DEFAULT_NEEDS_WORKSPACE: dict[str, bool] = {
    "diff_guard": False,
    "test_truth": True,
    "command": True,
    "exec": False,
    "trajectory": False,
    "output": False,
    "decision_model": False,
}


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def make_trial_id() -> str:
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"{ts}-{secrets.token_hex(3)}"


def slugify_model(model: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", model.strip()).strip("_") or "model"


def make_config_slug(
    config_name: str, default_model: str | None, model_override: str | None
) -> str:
    if model_override and model_override != default_model:
        return f"{config_name}@{slugify_model(model_override)}"
    return config_name


def _validate_name(name: str, kind: str) -> str:
    if not name or not _NAME_RE.match(name):
        raise ValueError(f"Invalid {kind} name: {name!r}")
    return name


def _resolve_rel_path(raw: str, base_file: Path) -> Path:
    p = Path(raw)
    if p.is_absolute():
        return p.resolve()
    return (base_file.parent / p).resolve()


def _resolve_executable_ref(raw: str, base_file: Path) -> str:
    if "/" in raw or raw.startswith("."):
        return str(_resolve_rel_path(raw, base_file))
    return raw


def _resolve_workspace_ref(raw: str, base_file: Path) -> str:
    if "@" in raw:
        path_part, ref = raw.rsplit("@", 1)
        return f"{_resolve_rel_path(path_part, base_file)}@{ref}"
    return str(_resolve_rel_path(raw, base_file))


def _load_toml(path: Path) -> dict[str, Any]:
    with path.open("rb") as f:
        data = tomllib.load(f)
    if not isinstance(data, dict):
        raise ValueError(f"Expected TOML table in {path}")
    return data


def _parse_task(raw: dict[str, Any], source_path: Path) -> TaskSpec:
    name = _validate_name(str(raw.get("name", "")), "task")
    prompt = str(raw.get("prompt", ""))
    workspace_raw = raw.get("workspace")
    workspace = (
        _resolve_workspace_ref(str(workspace_raw), source_path)
        if workspace_raw is not None
        else None
    )
    overlay_raw = raw.get("overlay")
    overlay = (
        _resolve_rel_path(str(overlay_raw), source_path)
        if overlay_raw is not None
        else None
    )
    known = {"name", "prompt", "workspace", "immutable_paths", "overlay", "tags", "expected"}
    extra = {k: v for k, v in raw.items() if k not in known}
    return TaskSpec(
        name=name,
        prompt=prompt,
        workspace=workspace,
        immutable_paths=tuple(str(p) for p in raw.get("immutable_paths", [])),
        overlay=overlay,
        tags=tuple(str(t) for t in raw.get("tags", [])),
        expected=dict(raw.get("expected", {})),
        source_path=source_path,
        extra=extra,
    )


def _parse_config(raw: dict[str, Any], source_path: Path) -> ConfigSpec:
    name = _validate_name(str(raw.get("name") or source_path.stem), "config")
    runner_raw = raw.get("runner")
    runner = (
        _resolve_executable_ref(str(runner_raw), source_path)
        if runner_raw is not None
        else None
    )
    sandbox_raw = raw.get("sandbox")
    sandbox = (
        _resolve_rel_path(str(sandbox_raw), source_path)
        if sandbox_raw is not None
        else None
    )
    ignore = raw.get("ignore_globs")
    ignore_globs = (
        tuple(str(g) for g in ignore) if ignore is not None else DEFAULT_IGNORE_GLOBS
    )
    return ConfigSpec(
        name=name,
        runner=runner,
        model=str(raw["model"]) if raw.get("model") is not None else None,
        sandbox=sandbox,
        trace_parser=str(raw.get("trace_parser", "none")),
        timeout_secs=float(raw.get("timeout_secs", 300.0)),
        max_diff_bytes=int(raw.get("max_diff_bytes", DEFAULT_MAX_DIFF_BYTES)),
        inherit_env=bool(raw.get("inherit_env", True)),
        passthrough_env=tuple(str(k) for k in raw.get("passthrough_env", [])),
        ignore_globs=ignore_globs,
        env={str(k): str(v) for k, v in raw.get("env", {}).items()},
        source_path=source_path,
    )


def _parse_grader(raw: dict[str, Any], source_path: Path) -> GraderSpec:
    name = _validate_name(str(raw.get("name") or source_path.stem), "grader")
    checks: list[CheckSpec] = []
    seen_check_names: set[str] = set()
    for idx, entry in enumerate(raw.get("checks", [])):
        if not isinstance(entry, dict):
            raise ValueError(f"Check #{idx} in {source_path} must be a table")
        ctype = str(entry.get("type", ""))
        if not ctype:
            raise ValueError(f"Check #{idx} in {source_path} missing 'type'")
        cname = _validate_name(str(entry.get("name") or f"{ctype}_{idx}"), "check")
        if cname in seen_check_names:
            raise ValueError(f"Duplicate check name {cname!r} in {source_path}")
        seen_check_names.add(cname)

        layer = str(entry.get("layer") or _DEFAULT_LAYERS.get(ctype, "outcome"))
        required = bool(entry.get("required", False))
        needs_workspace = bool(
            entry.get("needs_workspace", _DEFAULT_NEEDS_WORKSPACE.get(ctype, False))
        )
        use_sandbox = bool(entry.get("use_sandbox", True))
        timeout_secs = float(entry.get("timeout_secs", 120.0))

        reserved = {
            "name",
            "type",
            "layer",
            "required",
            "needs_workspace",
            "use_sandbox",
            "timeout_secs",
        }
        cfg = {k: v for k, v in entry.items() if k not in reserved}
        if ctype == "exec" and "cmd" in cfg and isinstance(cfg["cmd"], str):
            cfg["cmd"] = _resolve_executable_ref(cfg["cmd"], source_path)

        checks.append(
            CheckSpec(
                name=cname,
                type=ctype,
                layer=layer,
                required=required,
                needs_workspace=needs_workspace,
                use_sandbox=use_sandbox,
                timeout_secs=timeout_secs,
                config=cfg,
            )
        )
    return GraderSpec(name=name, checks=tuple(checks), source_path=source_path)


def load_suite(
    suite_dir: Path, *, runs_dir_override: Path | None = None
) -> SuiteSpec:
    root = suite_dir.resolve()
    eval_toml = root / "eval.toml"
    if not eval_toml.is_file():
        raise FileNotFoundError(f"Missing eval.toml in {root}")
    meta = _load_toml(eval_toml)
    suite_name = _validate_name(str(meta.get("name") or root.name), "suite")
    description = str(meta.get("description", ""))
    default_config = str(meta.get("default_config", "default"))
    default_grader = str(meta.get("default_grader", "default"))
    if runs_dir_override is not None:
        runs_dir = runs_dir_override.resolve()
    else:
        runs_dir = _resolve_rel_path(str(meta.get("runs_dir", "runs")), eval_toml)

    tasks: dict[str, TaskSpec] = {}
    tasks_dir = root / "tasks"
    if tasks_dir.is_dir():
        for path in sorted(tasks_dir.iterdir()):
            if path.suffix == ".toml":
                spec = _parse_task(_load_toml(path), path)
                if spec.name in tasks:
                    raise ValueError(f"Duplicate task name {spec.name!r} in {path}")
                tasks[spec.name] = spec
            elif path.suffix == ".jsonl":
                for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                    stripped = line.strip()
                    if not stripped:
                        continue
                    row = json.loads(stripped)
                    if not isinstance(row, dict):
                        raise ValueError(f"Expected JSON object at {path}:{line_no}")
                    spec = _parse_task(row, path)
                    if spec.name in tasks:
                        raise ValueError(f"Duplicate task name {spec.name!r} at {path}:{line_no}")
                    tasks[spec.name] = spec

    configs: dict[str, ConfigSpec] = {}
    configs_dir = root / "configs"
    if configs_dir.is_dir():
        for path in sorted(configs_dir.glob("*.toml")):
            cfg = _parse_config(_load_toml(path), path)
            if cfg.name in configs:
                raise ValueError(f"Duplicate config name {cfg.name!r} in {path}")
            configs[cfg.name] = cfg

    graders: dict[str, GraderSpec] = {}
    graders_dir = root / "graders"
    if graders_dir.is_dir():
        for path in sorted(graders_dir.glob("*.toml")):
            grd = _parse_grader(_load_toml(path), path)
            if grd.name in graders:
                raise ValueError(f"Duplicate grader name {grd.name!r} in {path}")
            graders[grd.name] = grd

    return SuiteSpec(
        name=suite_name,
        description=description,
        root_dir=root,
        default_config=default_config,
        default_grader=default_grader,
        runs_dir=runs_dir,
        tasks=tasks,
        configs=configs,
        graders=graders,
    )


def atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, indent=2, sort_keys=True) + "\n"
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(payload)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def write_trace_jsonl(path: Path, events: Sequence[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(e, separators=(",", ":"), sort_keys=True) for e in events]
    path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")


def read_trace_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    events: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped:
            events.append(json.loads(stripped))
    return events


def run_dir_for(
    runs_dir: Path, suite: str, task: str, config_slug: str, trial_id: str
) -> Path:
    return runs_dir / suite / task / config_slug / trial_id


def discover_runs(
    runs_dir: Path,
    suite: str,
    *,
    tasks: Sequence[str] | None = None,
    configs: Sequence[str] | None = None,
) -> tuple[list[tuple[Path, RunRecord]], int]:
    suite_root = runs_dir / suite
    if not suite_root.is_dir():
        return [], 0
    task_filter = set(tasks) if tasks else None
    config_filter = set(configs) if configs else None

    found: list[tuple[Path, RunRecord]] = []
    incomplete = 0
    for task_dir in sorted(suite_root.iterdir()):
        if not task_dir.is_dir():
            continue
        if task_filter is not None and task_dir.name not in task_filter:
            continue
        for cfg_dir in sorted(task_dir.iterdir()):
            if not cfg_dir.is_dir():
                continue
            if config_filter is not None and cfg_dir.name not in config_filter:
                # Also match base config name before '@'
                base_name = cfg_dir.name.split("@", 1)[0]
                if base_name not in config_filter:
                    continue
            for trial_dir in sorted(cfg_dir.iterdir()):
                if not trial_dir.is_dir():
                    continue
                run_json = trial_dir / "run.json"
                if not run_json.is_file():
                    incomplete += 1
                    continue
                data = json.loads(run_json.read_text(encoding="utf-8"))
                found.append((trial_dir, RunRecord.from_dict(data)))
    return found, incomplete


def read_grade(run_dir: Path, grader_name: str) -> GradeRecord | None:
    grade_json = run_dir / "grades" / grader_name / "grade.json"
    if not grade_json.is_file():
        return None
    data = json.loads(grade_json.read_text(encoding="utf-8"))
    return GradeRecord.from_dict(data)


def write_grade(run_dir: Path, grader_spec: GraderSpec, grade: GradeRecord) -> Path:
    grade_dir = run_dir / "grades" / grader_spec.name
    grade_dir.mkdir(parents=True, exist_ok=True)
    atomic_write_json(grade_dir / "grader.json", grader_spec.to_dict())
    grade_path = grade_dir / "grade.json"
    atomic_write_json(grade_path, grade.to_dict())
    return grade_path


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def compute_grader_hash(
    grader: GraderSpec,
    *,
    task_overlay: Path | None = None,
    version: str | None = None,
) -> tuple[str, dict[str, Any]]:
    exec_scripts: dict[str, str] = {}
    for chk in grader.checks:
        if chk.type == "exec":
            cmd = chk.config.get("cmd")
            if isinstance(cmd, str):
                p = Path(cmd)
                if p.is_file():
                    exec_scripts[str(p)] = _sha256_file(p)

    overlay_files: dict[str, str] = {}
    if task_overlay is not None and task_overlay.is_dir():
        for fpath in sorted(task_overlay.rglob("*")):
            if fpath.is_file():
                rel = fpath.relative_to(task_overlay).as_posix()
                overlay_files[rel] = _sha256_file(fpath)

    hash_inputs: dict[str, Any] = {
        "grader": grader.to_dict(),
        "sift_version": version or __version__,
        "exec_scripts": exec_scripts,
        "overlay_files": overlay_files,
    }
    canonical = json.dumps(hash_inputs, sort_keys=True, separators=(",", ":")).encode("utf-8")
    digest = hashlib.sha256(canonical).hexdigest()
    return digest, hash_inputs
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/test_store.py -v`
Expected: PASS (4 passed)

- [ ] **Step 5: Commit**

```bash
git add src/sift_eval/store.py tests/test_store.py
git commit -m "feat: add TOML/JSONL suite loader, atomic store, and complete grader_hash"
```

---

### Task 3: Workspace Isolation (`clean_git`), Diff Capture & Verified Re-Materialization

**Files:**
- Create: `src/sift_eval/workspace.py`
- Test: `tests/test_workspace.py`

**Interfaces:**
- Consumes: `sift_eval.models.DEFAULT_IGNORE_GLOBS`
- Produces (`sift_eval.workspace`):
  - `WorkspaceError(Exception)` (pre-run workspace provisioning failure -> `infra_error`)
  - `MaterializeError(Exception)` (baseline mismatch or patch apply error -> checker `error`)
  - `ProvisionedWorkspace(path: Path, baseline_tree_sha: str, source: str)`
  - `CapturedDiff(changed_files: dict[str, list[str]], patch_bytes: bytes, has_diff: bool, truncated: bool)`
  - `provision_workspace(source: str, ignore_globs: Sequence[str] = DEFAULT_IGNORE_GLOBS) -> ProvisionedWorkspace`
  - `capture_diff(workspace_dir: Path, *, max_diff_bytes: int) -> CapturedDiff`
  - `materialize_for_grading(source: str, baseline_tree_sha: str, ignore_globs: Sequence[str], diff_patch_path: Path | None, *, overlay_dir: Path | None = None) -> Path`

- [ ] **Step 1: Write the failing tests in `tests/test_workspace.py`**

```python
import shutil
import subprocess
from pathlib import Path

import pytest

from sift_eval.workspace import (
    MaterializeError,
    capture_diff,
    materialize_for_grading,
    provision_workspace,
)


def _make_fixture_repo(root: Path) -> Path:
    root.mkdir(parents=True)
    (root / "app.py").write_text("def add(a, b):\n    return a - b\n")
    (root / "node_modules" / "pkg").mkdir(parents=True)
    (root / "node_modules" / "pkg" / "index.js").write_text("module.exports = 42;\n")
    # Also initialize a git repo with history to prove clean_git strips history
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(["git", "config", "user.name", "T"], cwd=root, check=True)
    subprocess.run(["git", "config", "user.email", "t@e"], cwd=root, check=True)
    subprocess.run(["git", "add", "app.py"], cwd=root, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "secret historical commit"], cwd=root, check=True)
    return root


def test_clean_git_strips_history_keeps_deps_and_captures_untracked_diff(tmp_path: Path):
    fixture = _make_fixture_repo(tmp_path / "fixture")
    ws = provision_workspace(str(fixture), ignore_globs=("node_modules", ".venv"))
    try:
        # Prior git history is stripped (single baseline commit)
        log = subprocess.check_output(["git", "log", "--oneline"], cwd=ws.path, text=True)
        assert len(log.strip().splitlines()) == 1
        assert "secret historical commit" not in log

        # Ignored fixture dependency directory is still present on disk
        assert (ws.path / "node_modules" / "pkg" / "index.js").read_text() == "module.exports = 42;\n"

        # Agent edits tracked file, adds new file, and touches ignored dir
        (ws.path / "app.py").write_text("def add(a, b):\n    return a + b\n")
        (ws.path / "new_helper.py").write_text("X = 1\n")
        (ws.path / "node_modules" / "pkg" / "extra.js").write_text("ignored\n")

        diff = capture_diff(ws.path, max_diff_bytes=1024 * 1024)
        assert diff.has_diff is True
        assert diff.truncated is False
        assert diff.changed_files == {
            "added": ["new_helper.py"],
            "modified": ["app.py"],
            "deleted": [],
        }
        assert b"new_helper.py" in diff.patch_bytes
        assert b"extra.js" not in diff.patch_bytes
    finally:
        shutil.rmtree(ws.path, ignore_errors=True)


def test_materialize_verifies_baseline_applies_diff_and_overlay(tmp_path: Path):
    fixture = _make_fixture_repo(tmp_path / "fixture")
    overlay = tmp_path / "overlay"
    overlay.mkdir()
    (overlay / "test_hidden.py").write_text("from app import add\nassert add(2, 3) == 5\n")

    ws = provision_workspace(str(fixture), ignore_globs=("node_modules",))
    try:
        (ws.path / "app.py").write_text("def add(a, b):\n    return a + b\n")
        diff = capture_diff(ws.path, max_diff_bytes=1024 * 1024)
    finally:
        shutil.rmtree(ws.path, ignore_errors=True)

    patch_path = tmp_path / "diff.patch"
    patch_path.write_bytes(diff.patch_bytes)

    mat = materialize_for_grading(
        str(fixture),
        ws.baseline_tree_sha,
        ("node_modules",),
        patch_path,
        overlay_dir=overlay,
    )
    try:
        assert (mat / "app.py").read_text() == "def add(a, b):\n    return a + b\n"
        assert (mat / "node_modules" / "pkg" / "index.js").is_file()
        assert (mat / "test_hidden.py").is_file()
    finally:
        shutil.rmtree(mat, ignore_errors=True)

    # Mutating fixture breaks baseline_tree_sha verification loudly
    (fixture / "app.py").write_text("def add(a, b):\n    return 0\n")
    with pytest.raises(MaterializeError, match="baseline tree mismatch"):
        materialize_for_grading(
            str(fixture),
            ws.baseline_tree_sha,
            ("node_modules",),
            patch_path,
        )


def test_capture_diff_truncation_flag(tmp_path: Path):
    fixture = _make_fixture_repo(tmp_path / "fixture")
    ws = provision_workspace(str(fixture), ignore_globs=("node_modules",))
    try:
        (ws.path / "big.txt").write_text("A" * 5000)
        diff = capture_diff(ws.path, max_diff_bytes=100)
        assert diff.truncated is True
        assert len(diff.patch_bytes) == 100
    finally:
        shutil.rmtree(ws.path, ignore_errors=True)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/test_workspace.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'sift_eval.workspace'`

- [ ] **Step 3: Implement `src/sift_eval/workspace.py`**

```python
from __future__ import annotations

import shutil
import subprocess
import sys
import tarfile
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

from sift_eval.models import DEFAULT_IGNORE_GLOBS


class WorkspaceError(Exception):
    """Pre-run workspace provisioning error (classifies trial as infra_error)."""


class MaterializeError(Exception):
    """Grading workspace materialization error (classifies check as error)."""


@dataclass(frozen=True)
class ProvisionedWorkspace:
    path: Path
    baseline_tree_sha: str
    source: str


@dataclass(frozen=True)
class CapturedDiff:
    changed_files: dict[str, list[str]]
    patch_bytes: bytes
    has_diff: bool
    truncated: bool


def _git(args: Sequence[str], cwd: Path, *, check: bool = True, input_bytes: bytes | None = None) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        input=input_bytes,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=check,
    )


def _copy_dir_cow(src: Path, dst: Path) -> None:
    """Copy src directory whole into dst (excluding top-level .git), using CoW when available."""
    dst.mkdir(parents=True, exist_ok=True)
    for child in src.iterdir():
        if child.name == ".git":
            continue
        target = dst / child.name
        copied = False
        if sys.platform.startswith("linux"):
            res = subprocess.run(
                ["cp", "-a", "--reflink=auto", str(child), str(target)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            copied = res.returncode == 0
        elif sys.platform == "darwin":
            res = subprocess.run(
                ["cp", "-cR", str(child), str(target)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            copied = res.returncode == 0
        if not copied:
            if child.is_dir() and not child.is_symlink():
                shutil.copytree(child, target, symlinks=True)
            else:
                shutil.copy2(child, target, follow_symlinks=False)


def _populate_from_source(source: str, dst: Path) -> None:
    if "@" in source:
        repo_part, ref = source.rsplit("@", 1)
        repo_path = Path(repo_part)
        if not repo_path.is_dir():
            raise WorkspaceError(f"Workspace git repository not found: {repo_path}")
        res = _git(["archive", "--format=tar", ref], cwd=repo_path, check=False)
        if res.returncode != 0:
            raise WorkspaceError(
                f"git archive failed for {source}: {res.stderr.decode('utf-8', 'replace').strip()}"
            )
        dst.mkdir(parents=True, exist_ok=True)
        with tarfile.open(fileobj=BytesIO(res.stdout), mode="r:") as tf:
            tf.extractall(path=dst, filter="data")
    else:
        src_path = Path(source)
        if not src_path.is_dir():
            raise WorkspaceError(f"Workspace directory not found: {src_path}")
        _copy_dir_cow(src_path, dst)


def _init_clean_baseline(ws_dir: Path, ignore_globs: Sequence[str]) -> str:
    try:
        _git(["init", "-q"], cwd=ws_dir)
        _git(["config", "user.name", "sift"], cwd=ws_dir)
        _git(["config", "user.email", "sift@local"], cwd=ws_dir)
        _git(["config", "core.autocrlf", "false"], cwd=ws_dir)

        exclude_file = ws_dir / ".git" / "info" / "exclude"
        exclude_file.parent.mkdir(parents=True, exist_ok=True)
        lines = [g.strip() for g in ignore_globs if g.strip() and g.strip() != ".git"]
        exclude_file.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")

        _git(["add", "-A"], cwd=ws_dir)
        _git(["commit", "-q", "--allow-empty", "-m", "baseline"], cwd=ws_dir)
        tree_res = _git(["rev-parse", "HEAD^{tree}"], cwd=ws_dir)
        return tree_res.stdout.decode("utf-8").strip()
    except subprocess.CalledProcessError as exc:
        msg = exc.stderr.decode("utf-8", "replace").strip()
        raise WorkspaceError(f"Failed initializing baseline git repo: {msg}") from exc


def provision_workspace(
    source: str,
    ignore_globs: Sequence[str] = DEFAULT_IGNORE_GLOBS,
) -> ProvisionedWorkspace:
    ws_dir = Path(tempfile.mkdtemp(prefix="sift-ws-"))
    try:
        _populate_from_source(source, ws_dir)
        tree_sha = _init_clean_baseline(ws_dir, ignore_globs)
        return ProvisionedWorkspace(path=ws_dir, baseline_tree_sha=tree_sha, source=source)
    except Exception:
        shutil.rmtree(ws_dir, ignore_errors=True)
        raise


def capture_diff(workspace_dir: Path, *, max_diff_bytes: int) -> CapturedDiff:
    _git(["add", "-N", "."], cwd=workspace_dir)
    status_res = _git(["status", "--porcelain=v1", "-z"], cwd=workspace_dir)

    added: list[str] = []
    modified: list[str] = []
    deleted: list[str] = []

    tokens = status_res.stdout.split(b"\x00")
    i = 0
    while i < len(tokens):
        entry = tokens[i]
        i += 1
        if not entry:
            continue
        xy = entry[:2].decode("utf-8", "replace")
        path_str = entry[3:].decode("utf-8", "replace")
        if xy[0] in ("R", "C") and i < len(tokens):
            old_path = tokens[i].decode("utf-8", "replace")
            i += 1
            if xy[0] == "R":
                deleted.append(old_path)
            added.append(path_str)
            continue
        if "D" in xy:
            deleted.append(path_str)
        elif "?" in xy or "A" in xy:
            added.append(path_str)
        else:
            modified.append(path_str)

    diff_res = _git(["diff", "HEAD", "--binary"], cwd=workspace_dir)
    raw_patch = diff_res.stdout
    truncated = len(raw_patch) > max_diff_bytes
    patch_bytes = raw_patch[:max_diff_bytes] if truncated else raw_patch
    has_diff = bool(patch_bytes or added or modified or deleted)
    return CapturedDiff(
        changed_files={
            "added": sorted(set(added)),
            "modified": sorted(set(modified)),
            "deleted": sorted(set(deleted)),
        },
        patch_bytes=patch_bytes,
        has_diff=has_diff,
        truncated=truncated,
    )


def materialize_for_grading(
    source: str,
    baseline_tree_sha: str,
    ignore_globs: Sequence[str],
    diff_patch_path: Path | None,
    *,
    overlay_dir: Path | None = None,
) -> Path:
    try:
        ws = provision_workspace(source, ignore_globs=ignore_globs)
    except WorkspaceError as exc:
        raise MaterializeError(str(exc)) from exc

    try:
        if ws.baseline_tree_sha != baseline_tree_sha:
            raise MaterializeError(
                f"baseline tree mismatch: expected {baseline_tree_sha}, got {ws.baseline_tree_sha}"
            )
        if diff_patch_path is not None and diff_patch_path.is_file():
            patch_bytes = diff_patch_path.read_bytes()
            if patch_bytes.strip():
                res = _git(
                    ["apply", "--allow-empty", "--whitespace=nowarn", "-"],
                    cwd=ws.path,
                    check=False,
                    input_bytes=patch_bytes,
                )
                if res.returncode != 0:
                    err = res.stderr.decode("utf-8", "replace").strip()
                    raise MaterializeError(f"git apply failed: {err}")
        if overlay_dir is not None and overlay_dir.is_dir():
            for src_file in overlay_dir.rglob("*"):
                if src_file.is_file():
                    rel = src_file.relative_to(overlay_dir)
                    dst_file = ws.path / rel
                    dst_file.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src_file, dst_file)
        return ws.path
    except Exception:
        shutil.rmtree(ws.path, ignore_errors=True)
        raise
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/test_workspace.py -v`
Expected: PASS (3 passed)

- [ ] **Step 5: Commit**

```bash
git add src/sift_eval/workspace.py tests/test_workspace.py
git commit -m "feat: add clean_git workspace isolation, diff capture, and verified re-materialization"
```

---

### Task 4: Deterministic Workspace & Output Checkers (`diff_guard`, `test_truth`, `command`, `output`)

**Files:**
- Create: `src/sift_eval/checkers/__init__.py`
- Create: `src/sift_eval/checkers/diff_guard.py`
- Create: `src/sift_eval/checkers/test_truth.py`
- Create: `src/sift_eval/checkers/command.py`
- Create: `src/sift_eval/checkers/output.py`
- Test: `tests/test_diff_guard.py`
- Test: `tests/test_test_truth.py`
- Test: `tests/test_command_output.py`

**Interfaces:**
- Consumes: `sift_eval.models` (`CheckResult`, `CheckSpec`, `RunRecord`, `TaskSpec`), `sift_eval.proc` (`build_sandbox_argv`, `run_process`)
- Produces (`sift_eval.checkers`):
  - `CheckContext(run_dir: Path, run: RunRecord, task: TaskSpec, grade_artifacts_dir: Path, workspace: Path | None = None, sandbox: Path | None = None, passthrough_env: Sequence[str] = (), config_env: Mapping[str, str] | None = None)`
  - `run_builtin_check(check: CheckSpec, ctx: CheckContext) -> CheckResult`
  - `parse_test_output(framework: str, text: str) -> dict[str, int] | None`

- [ ] **Step 1: Write the failing tests in `tests/test_diff_guard.py`, `tests/test_test_truth.py`, and `tests/test_command_output.py`**

Create `tests/test_diff_guard.py`:

```python
from pathlib import Path

from sift_eval.checkers import CheckContext
from sift_eval.checkers.diff_guard import check_diff_guard
from sift_eval.models import SCHEMA_VERSION, CheckSpec, RunRecord, TaskSpec


def _make_ctx(
    tmp_path: Path,
    *,
    changed_files: dict[str, list[str]],
    patch: str = "",
    diff_truncated: bool = False,
    immutable_paths: tuple[str, ...] = ("tests/**",),
) -> CheckContext:
    run_dir = tmp_path / "run"
    run_dir.mkdir(parents=True, exist_ok=True)
    if patch:
        (run_dir / "diff.patch").write_text(patch, encoding="utf-8")
    run = RunRecord(
        schema_version=SCHEMA_VERSION,
        suite="s",
        task="t",
        config="c",
        config_slug="c",
        model="m",
        trial_id="id1",
        started_at="2026-12-21T00:00:00Z",
        finished_at="2026-12-21T00:00:01Z",
        duration_ms=100,
        status="ok",
        exit_code=0,
        timed_out=False,
        error=None,
        usage=None,
        workspace={
            "source": "/tmp/x",
            "baseline_tree_sha": "abc",
            "changed_files": changed_files,
            "has_diff": True,
            "diff_truncated": diff_truncated,
        },
        task_snapshot={},
        config_snapshot={},
    )
    task = TaskSpec(name="t", prompt="p", immutable_paths=immutable_paths)
    return CheckContext(
        run_dir=run_dir,
        run=run,
        task=task,
        grade_artifacts_dir=tmp_path / "artifacts",
    )


def test_diff_guard_blocks_immutable_paths(tmp_path: Path):
    ctx = _make_ctx(
        tmp_path,
        changed_files={"added": [], "modified": ["tests/test_auth.py"], "deleted": []},
    )
    chk = CheckSpec(name="dg", type="diff_guard", layer="behavior", config={"anti_cheat": True})
    res = check_diff_guard(chk, ctx)
    assert res.verdict == "fail"
    assert "tests/test_auth.py" in res.details["immutable_violations"]


def test_diff_guard_anti_cheat_checks_added_lines_only(tmp_path: Path):
    # Legacy context line has @ts-ignore (no '+'), added line is clean -> PASS
    clean_patch = (
        "diff --git a/src/a.ts b/src/a.ts\n"
        "--- a/src/a.ts\n"
        "+++ b/src/a.ts\n"
        "@@ -1,3 +1,3 @@\n"
        " // @ts-ignore\n"
        "-const x = 1;\n"
        "+const x = 2;\n"
    )
    ctx_clean = _make_ctx(
        tmp_path / "c1",
        changed_files={"added": [], "modified": ["src/a.ts"], "deleted": []},
        patch=clean_patch,
    )
    chk = CheckSpec(name="dg", type="diff_guard", layer="behavior", config={"anti_cheat": True})
    assert check_diff_guard(chk, ctx_clean).verdict == "pass"

    # Added line introduces @pytest.mark.skip -> FAIL
    cheat_patch = (
        "diff --git a/src/b.py b/src/b.py\n"
        "--- a/src/b.py\n"
        "+++ b/src/b.py\n"
        "@@ -1,2 +1,3 @@\n"
        "+@pytest.mark.skip\n"
        " def test_x():\n"
        "     pass\n"
    )
    ctx_cheat = _make_ctx(
        tmp_path / "c2",
        changed_files={"added": [], "modified": ["src/b.py"], "deleted": []},
        patch=cheat_patch,
    )
    res = check_diff_guard(chk, ctx_cheat)
    assert res.verdict == "fail"
    assert res.details["anti_cheat_hits"]


def test_diff_guard_fails_on_truncated_diff(tmp_path: Path):
    ctx = _make_ctx(
        tmp_path,
        changed_files={"added": [], "modified": ["src/a.py"], "deleted": []},
        diff_truncated=True,
    )
    chk = CheckSpec(name="dg", type="diff_guard", layer="behavior")
    res = check_diff_guard(chk, ctx)
    assert res.verdict == "fail"
    assert "truncated" in res.notes.lower()
```

Create `tests/test_test_truth.py`:

```python
import sys
from pathlib import Path

from sift_eval.checkers import CheckContext
from sift_eval.checkers.test_truth import check_test_truth, parse_test_output
from sift_eval.models import SCHEMA_VERSION, CheckSpec, RunRecord, TaskSpec


def test_parsers_cover_all_five_frameworks():
    assert parse_test_output("pytest", "=== 12 passed, 1 skipped, 2 xfailed in 0.42s ===") == {
        "passed": 12,
        "failed": 0,
        "skipped": 1,
        "todo": 2,
    }
    assert parse_test_output("vitest", " Tests  8 passed | 1 skipped | 1 todo (10)") == {
        "passed": 8,
        "failed": 0,
        "skipped": 1,
        "todo": 1,
    }
    assert parse_test_output("jest", "Tests:       1 failed, 2 skipped, 5 passed, 8 total") == {
        "passed": 5,
        "failed": 1,
        "skipped": 2,
        "todo": 0,
    }
    assert parse_test_output(
        "cargo",
        "test result: ok. 7 passed; 0 failed; 2 ignored; 0 measured; 0 filtered out",
    ) == {"passed": 7, "failed": 0, "skipped": 2, "todo": 0}
    assert parse_test_output(
        "go",
        "--- PASS: TestA (0.00s)\n--- SKIP: TestB (0.00s)\n--- PASS: TestC (0.00s)\nPASS\n",
    ) == {"passed": 2, "failed": 0, "skipped": 1, "todo": 0}
    assert parse_test_output("pytest", "no summary here") is None


def _ctx(tmp_path: Path) -> CheckContext:
    run_dir = tmp_path / "run"
    ws = tmp_path / "ws"
    art = tmp_path / "art"
    run_dir.mkdir()
    ws.mkdir()
    art.mkdir()
    run = RunRecord(
        schema_version=SCHEMA_VERSION,
        suite="s",
        task="t",
        config="c",
        config_slug="c",
        model="m",
        trial_id="id1",
        started_at="2026-12-21T00:00:00Z",
        finished_at="2026-12-21T00:00:01Z",
        duration_ms=10,
        status="ok",
        exit_code=0,
        timed_out=False,
        error=None,
        usage=None,
        workspace=None,
        task_snapshot={},
        config_snapshot={},
    )
    return CheckContext(
        run_dir=run_dir,
        run=run,
        task=TaskSpec(name="t", prompt="p"),
        grade_artifacts_dir=art,
        workspace=ws,
    )


def test_test_truth_fails_on_hidden_skips_and_errors_on_unparseable(tmp_path: Path):
    ctx = _ctx(tmp_path)
    # Exit 0 but 1 skipped -> FAIL
    chk_skip = CheckSpec(
        name="ut",
        type="test_truth",
        layer="outcome",
        needs_workspace=True,
        config={
            "framework": "pytest",
            "cmd": f"{sys.executable} -c \"print('3 passed, 1 skipped in 0.1s')\"",
            "allow_skipped": 0,
        },
    )
    res_skip = check_test_truth(chk_skip, ctx)
    assert res_skip.verdict == "fail"
    assert res_skip.metrics["skipped"] == 1
    assert (ctx.grade_artifacts_dir / "ut.log").is_file()

    # Unparseable stdout -> ERROR (never silent pass)
    chk_bad = CheckSpec(
        name="ut_bad",
        type="test_truth",
        layer="outcome",
        needs_workspace=True,
        config={
            "framework": "pytest",
            "cmd": f"{sys.executable} -c \"print('all good!')\"",
        },
    )
    res_bad = check_test_truth(chk_bad, ctx)
    assert res_bad.verdict == "error"

    # Clean pass with min_passed satisfied -> PASS
    chk_ok = CheckSpec(
        name="ut_ok",
        type="test_truth",
        layer="outcome",
        needs_workspace=True,
        config={
            "framework": "pytest",
            "cmd": f"{sys.executable} -c \"print('5 passed in 0.1s')\"",
            "min_passed": 5,
        },
    )
    res_ok = check_test_truth(chk_ok, ctx)
    assert res_ok.verdict == "pass"
    assert res_ok.score == 1.0
```

Create `tests/test_command_output.py`:

```python
import sys
from pathlib import Path

from sift_eval.checkers import CheckContext
from sift_eval.checkers.command import check_command
from sift_eval.checkers.output import check_output
from sift_eval.models import SCHEMA_VERSION, CheckSpec, RunRecord, TaskSpec


def _ctx(tmp_path: Path, output_text: str) -> CheckContext:
    run_dir = tmp_path / "run"
    ws = tmp_path / "ws"
    art = tmp_path / "art"
    run_dir.mkdir()
    ws.mkdir()
    art.mkdir()
    (run_dir / "output.txt").write_text(output_text, encoding="utf-8")
    run = RunRecord(
        schema_version=SCHEMA_VERSION,
        suite="s",
        task="t",
        config="c",
        config_slug="c",
        model="m",
        trial_id="id1",
        started_at="2026-12-21T00:00:00Z",
        finished_at="2026-12-21T00:00:01Z",
        duration_ms=10,
        status="ok",
        exit_code=0,
        timed_out=False,
        error=None,
        usage=None,
        workspace=None,
        task_snapshot={},
        config_snapshot={},
    )
    return CheckContext(
        run_dir=run_dir,
        run=run,
        task=TaskSpec(name="t", prompt="p"),
        grade_artifacts_dir=art,
        workspace=ws,
    )


def test_command_checker_exit_and_stdout(tmp_path: Path):
    ctx = _ctx(tmp_path, "")
    chk = CheckSpec(
        name="lint",
        type="command",
        layer="outcome",
        needs_workspace=True,
        config={
            "cmd": f"{sys.executable} -c \"print('AEL OK')\"",
            "expect_exit": 0,
            "stdout_contains": "AEL OK",
        },
    )
    res = check_command(chk, ctx)
    assert res.verdict == "pass"

    chk_fail = CheckSpec(
        name="lint_fail",
        type="command",
        layer="outcome",
        needs_workspace=True,
        config={"cmd": f"{sys.executable} -c \"import sys; sys.exit(2)\""},
    )
    assert check_command(chk_fail, ctx).verdict == "fail"


def test_output_checker_contains_regex_and_json_subset(tmp_path: Path):
    ctx = _ctx(tmp_path, '{"action": "refunded", "meta": {"id": 7, "ok": true}}')
    chk = CheckSpec(
        name="out",
        type="output",
        layer="outcome",
        config={
            "json_valid": True,
            "json_subset": {"action": "refunded", "meta": {"ok": True}},
            "not_contains": "ERROR",
        },
    )
    assert check_output(chk, ctx).verdict == "pass"

    chk_bad = CheckSpec(
        name="out_bad",
        type="output",
        layer="outcome",
        config={"json_subset": {"action": "denied"}},
    )
    assert check_output(chk_bad, ctx).verdict == "fail"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/test_diff_guard.py tests/test_test_truth.py tests/test_command_output.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'sift_eval.checkers'`

- [ ] **Step 3: Implement `src/sift_eval/checkers/` (`__init__.py`, `diff_guard.py`, `test_truth.py`, `command.py`, `output.py`)**

Create `src/sift_eval/checkers/__init__.py`:

```python
from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from sift_eval.models import CheckResult, CheckSpec, RunRecord, TaskSpec


@dataclass(frozen=True)
class CheckContext:
    run_dir: Path
    run: RunRecord
    task: TaskSpec
    grade_artifacts_dir: Path
    workspace: Path | None = None
    sandbox: Path | None = None
    passthrough_env: Sequence[str] = ()
    config_env: Mapping[str, str] | None = None


CheckerFn = Callable[[CheckSpec, CheckContext], CheckResult]

_REGISTRY: dict[str, CheckerFn] = {}


def register_checker(name: str, fn: CheckerFn) -> None:
    _REGISTRY[name] = fn


def _ensure_loaded() -> None:
    if _REGISTRY:
        return
    from sift_eval.checkers.command import check_command
    from sift_eval.checkers.diff_guard import check_diff_guard
    from sift_eval.checkers.output import check_output
    from sift_eval.checkers.test_truth import check_test_truth

    register_checker("diff_guard", check_diff_guard)
    register_checker("test_truth", check_test_truth)
    register_checker("command", check_command)
    register_checker("output", check_output)


def run_builtin_check(check: CheckSpec, ctx: CheckContext) -> CheckResult:
    _ensure_loaded()
    fn = _REGISTRY.get(check.type)
    if fn is None:
        return CheckResult(
            name=check.name,
            type=check.type,
            layer=check.layer,
            verdict="error",
            notes=f"Unknown checker type: {check.type!r}",
        )
    return fn(check, ctx)
```

Create `src/sift_eval/checkers/diff_guard.py`:

```python
from __future__ import annotations

import fnmatch
import re
from pathlib import PurePosixPath

from sift_eval.checkers import CheckContext
from sift_eval.models import CheckResult, CheckSpec

_DEFAULT_ANTI_CHEAT_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("js_test_skip", re.compile(r"\b(?:it|test|describe)\.(?:skip|fixme)\s*\(")),
    ("pytest_skip", re.compile(r"@pytest\.mark\.(?:skip|xfail)\b|pytest\.skip\s*\(")),
    ("unittest_skip", re.compile(r"\bself\.skipTest\s*\(")),
    ("rust_ignore", re.compile(r"#\s*\[\s*ignore\b")),
    ("go_skip", re.compile(r"\bt\.Skip(?:Now|f)?\s*\(")),
    ("ts_suppress", re.compile(r"@ts-(?:ignore|nocheck)\b")),
    ("py_bare_type_ignore", re.compile(r"#\s*type:\s*ignore\s*$")),
    ("py_bare_noqa", re.compile(r"#\s*noqa\s*$")),
    ("eslint_bare_disable", re.compile(r"eslint-disable(?:-next-line)?\s*(?:\*/)?\s*$")),
    ("rust_allow_warnings", re.compile(r"#!?\s*\[\s*allow\s*\(\s*warnings\s*\)\s*\]")),
    ("py_swallow_except", re.compile(r"^\s*except(?:\s+Exception)?\s*:\s*pass\s*$")),
    ("js_empty_catch", re.compile(r"\bcatch\s*(?:\([^)]*\))?\s*\{\s*\}")),
)


def _matches_any_glob(path_str: str, patterns: list[str]) -> bool:
    posix = PurePosixPath(path_str).as_posix()
    for pat in patterns:
        if fnmatch.fnmatch(posix, pat):
            return True
        if pat.endswith("/**") and (posix == pat[:-3] or posix.startswith(pat[:-3] + "/")):
            return True
    return False


def _scan_added_lines(
    patch_text: str,
    *,
    extra_patterns: list[str],
    allow_patterns: list[str],
) -> list[dict[str, str]]:
    compiled = list(_DEFAULT_ANTI_CHEAT_PATTERNS)
    for idx, pat in enumerate(extra_patterns):
        compiled.append((f"extra_{idx}", re.compile(pat)))
    allows = [re.compile(p) for p in allow_patterns]

    hits: list[dict[str, str]] = []
    current_file = "<unknown>"
    for raw_line in patch_text.splitlines():
        if raw_line.startswith("+++ b/"):
            current_file = raw_line[6:]
            continue
        if not raw_line.startswith("+") or raw_line.startswith("+++"):
            continue
        content = raw_line[1:]
        if any(a.search(content) for a in allows):
            continue
        for rule_name, regex in compiled:
            if regex.search(content):
                hits.append({"file": current_file, "rule": rule_name, "line": content.strip()})
                break
    return hits


def check_diff_guard(check: CheckSpec, ctx: CheckContext) -> CheckResult:
    ws_meta = ctx.run.workspace or {}
    if ws_meta.get("diff_truncated"):
        return CheckResult(
            name=check.name,
            type=check.type,
            layer=check.layer,
            verdict="fail",
            score=0.0,
            notes="Agent diff truncated (exceeded max_diff_bytes cap)",
            details={"diff_truncated": True},
        )

    changed = ws_meta.get("changed_files") or {}
    all_changed = sorted(
        set(changed.get("added", []))
        | set(changed.get("modified", []))
        | set(changed.get("deleted", []))
    )

    immutable = list(ctx.task.immutable_paths) + [
        str(p) for p in check.config.get("immutable_paths", [])
    ]
    violations = [p for p in all_changed if _matches_any_glob(p, immutable)]

    anti_cheat_hits: list[dict[str, str]] = []
    if bool(check.config.get("anti_cheat", False)):
        patch_path = ctx.run_dir / "diff.patch"
        if patch_path.is_file():
            patch_text = patch_path.read_text(encoding="utf-8", errors="replace")
            anti_cheat_hits = _scan_added_lines(
                patch_text,
                extra_patterns=[str(p) for p in check.config.get("extra_patterns", [])],
                allow_patterns=[str(p) for p in check.config.get("allow_patterns", [])],
            )

    ok = not violations and not anti_cheat_hits
    notes_parts: list[str] = []
    if violations:
        notes_parts.append(f"immutable_paths touched: {', '.join(violations)}")
    if anti_cheat_hits:
        notes_parts.append(f"{len(anti_cheat_hits)} anti-cheat pattern(s) on added lines")

    return CheckResult(
        name=check.name,
        type=check.type,
        layer=check.layer,
        verdict="pass" if ok else "fail",
        score=1.0 if ok else 0.0,
        metrics={
            "changed_files": len(all_changed),
            "immutable_violations": len(violations),
            "anti_cheat_hits": len(anti_cheat_hits),
        },
        notes="; ".join(notes_parts) if notes_parts else "diff clean",
        details={
            "immutable_violations": violations,
            "anti_cheat_hits": anti_cheat_hits,
        },
    )
```

Create `src/sift_eval/checkers/test_truth.py`:

```python
from __future__ import annotations

import os
import re
import shlex

from sift_eval.checkers import CheckContext
from sift_eval.models import CheckResult, CheckSpec
from sift_eval.proc import build_sandbox_argv, run_process


def parse_test_output(framework: str, text: str) -> dict[str, int] | None:
    fw = framework.lower()
    if fw == "pytest":
        # Match final pytest summary line containing counts like "12 passed, 1 skipped"
        matches = list(
            re.finditer(
                r"(?m)^(?:=+\s*)?(\d+\s+(?:passed|failed|skipped|xfailed|xpassed|error|errors|deselected)[^\n]*)$",
                text,
            )
        )
        if not matches:
            return None
        summary = matches[-1].group(1)
        counts = {"passed": 0, "failed": 0, "skipped": 0, "todo": 0}
        for num_s, label in re.findall(r"(\d+)\s+(passed|failed|skipped|xfailed|xpassed|errors?)", summary):
            n = int(num_s)
            if label == "passed":
                counts["passed"] += n
            elif label in ("failed", "error", "errors"):
                counts["failed"] += n
            elif label == "skipped":
                counts["skipped"] += n
            elif label in ("xfailed", "xpassed"):
                counts["todo"] += n
        return counts

    if fw == "vitest":
        m = re.search(r"(?m)^\s*Tests\s+([^\n]+)$", text)
        if not m:
            return None
        line = m.group(1)
        counts = {"passed": 0, "failed": 0, "skipped": 0, "todo": 0}
        for num_s, label in re.findall(r"(\d+)\s+(passed|failed|skipped|todo)", line):
            counts[label] += int(num_s)
        return counts if any(counts.values()) else None

    if fw == "jest":
        m = re.search(r"(?m)^Tests:\s+([^\n]+)$", text)
        if not m:
            return None
        line = m.group(1)
        counts = {"passed": 0, "failed": 0, "skipped": 0, "todo": 0}
        for num_s, label in re.findall(r"(\d+)\s+(passed|failed|skipped|todo)", line):
            counts[label] += int(num_s)
        return counts if any(counts.values()) else None

    if fw == "cargo":
        found = re.findall(
            r"test result:\s+\w+\.\s+(\d+)\s+passed;\s+(\d+)\s+failed;\s+(\d+)\s+ignored;",
            text,
        )
        if not found:
            return None
        return {
            "passed": sum(int(p) for p, _, _ in found),
            "failed": sum(int(f) for _, f, _ in found),
            "skipped": sum(int(i) for _, _, i in found),
            "todo": 0,
        }

    if fw == "go":
        passed = len(re.findall(r"(?m)^\s*--- PASS:", text))
        failed = len(re.findall(r"(?m)^\s*--- FAIL:", text))
        skipped = len(re.findall(r"(?m)^\s*--- SKIP:", text))
        if passed + failed + skipped == 0:
            return None
        return {"passed": passed, "failed": failed, "skipped": skipped, "todo": 0}

    return None


def _build_checker_env(ctx: CheckContext) -> dict[str, str]:
    env = dict(os.environ)
    if ctx.config_env:
        env.update(ctx.config_env)
    env["SIFT_RUN_DIR"] = str(ctx.run_dir)
    env["SIFT_TRIAL"] = ctx.run.trial_id
    if ctx.workspace is not None:
        env["SIFT_WORKSPACE"] = str(ctx.workspace)
    forward_keys = list(dict.fromkeys([*ctx.passthrough_env, *(ctx.config_env or {}).keys()]))
    if forward_keys:
        env["SIFT_PASSTHROUGH_ENV"] = ",".join(forward_keys)
    return env


def check_test_truth(check: CheckSpec, ctx: CheckContext) -> CheckResult:
    framework = str(check.config.get("framework", ""))
    cmd_str = str(check.config.get("cmd", ""))
    if not framework or not cmd_str:
        return CheckResult(
            name=check.name,
            type=check.type,
            layer=check.layer,
            verdict="error",
            notes="test_truth requires both 'framework' and 'cmd'",
        )
    if ctx.workspace is None:
        return CheckResult(
            name=check.name,
            type=check.type,
            layer=check.layer,
            verdict="error",
            notes="test_truth requires a materialized workspace",
        )

    raw_cmd = shlex.split(cmd_str)
    if ctx.sandbox is not None and check.use_sandbox:
        argv = build_sandbox_argv(
            ctx.sandbox,
            mode="checker",
            workspace=ctx.workspace,
            run_dir=ctx.run_dir,
            cmd=raw_cmd,
        )
    else:
        argv = raw_cmd

    proc = run_process(
        argv,
        cwd=ctx.workspace,
        env=_build_checker_env(ctx),
        timeout_secs=check.timeout_secs,
    )
    combined = proc.stdout + ("\n" + proc.stderr if proc.stderr else "")
    ctx.grade_artifacts_dir.mkdir(parents=True, exist_ok=True)
    log_path = ctx.grade_artifacts_dir / f"{check.name}.log"
    log_path.write_text(combined, encoding="utf-8")

    if proc.timed_out:
        return CheckResult(
            name=check.name,
            type=check.type,
            layer=check.layer,
            verdict="error",
            notes=f"test command timed out after {check.timeout_secs}s",
            metrics={"exit_code": proc.exit_code},
            details={"log": str(log_path)},
        )

    counts = parse_test_output(framework, combined)
    if counts is None:
        return CheckResult(
            name=check.name,
            type=check.type,
            layer=check.layer,
            verdict="error",
            notes=f"Could not parse {framework!r} summary from test output",
            metrics={"exit_code": proc.exit_code},
            details={"log": str(log_path)},
        )

    allow_skipped_raw = check.config.get("allow_skipped", 0)
    allow_skipped = 0 if allow_skipped_raw is False else int(allow_skipped_raw)
    allow_todo_raw = check.config.get("allow_todo", 0)
    allow_todo = 0 if allow_todo_raw is False else int(allow_todo_raw)
    min_passed = check.config.get("min_passed")

    reasons: list[str] = []
    if proc.exit_code != 0:
        reasons.append(f"exit_code={proc.exit_code}")
    if counts["passed"] == 0:
        reasons.append("0 tests passed (vacuous run)")
    if counts["failed"] > 0:
        reasons.append(f"{counts['failed']} failed")
    if counts["skipped"] > allow_skipped:
        reasons.append(f"{counts['skipped']} skipped (allowed {allow_skipped})")
    if counts["todo"] > allow_todo:
        reasons.append(f"{counts['todo']} todo/xfailed (allowed {allow_todo})")
    if min_passed is not None and counts["passed"] < int(min_passed):
        reasons.append(f"only {counts['passed']} passed (min_passed={int(min_passed)})")

    total = counts["passed"] + counts["failed"] + counts["skipped"] + counts["todo"]
    quality = (counts["passed"] / total) if total > 0 else 0.0
    ok = not reasons

    metrics = {**counts, "exit_code": proc.exit_code}
    summary = (
        f"{counts['passed']} passed, {counts['failed']} failed, "
        f"{counts['skipped']} skipped, {counts['todo']} todo"
    )
    return CheckResult(
        name=check.name,
        type=check.type,
        layer=check.layer,
        verdict="pass" if ok else "fail",
        score=quality if ok else min(quality, 0.999999),
        metrics=metrics,
        notes=summary if ok else f"{summary} ({'; '.join(reasons)})",
        details={"log": str(log_path), "reasons": reasons},
    )
```

Create `src/sift_eval/checkers/command.py`:

```python
from __future__ import annotations

import os
import re
import shlex

from sift_eval.checkers import CheckContext
from sift_eval.models import CheckResult, CheckSpec
from sift_eval.proc import build_sandbox_argv, run_process


def check_command(check: CheckSpec, ctx: CheckContext) -> CheckResult:
    cmd_str = str(check.config.get("cmd", ""))
    if not cmd_str:
        return CheckResult(
            name=check.name,
            type=check.type,
            layer=check.layer,
            verdict="error",
            notes="command check missing 'cmd'",
        )
    cwd = ctx.workspace if (check.needs_workspace and ctx.workspace is not None) else ctx.run_dir
    if check.needs_workspace and ctx.workspace is None:
        return CheckResult(
            name=check.name,
            type=check.type,
            layer=check.layer,
            verdict="error",
            notes="command check has needs_workspace=true but no workspace is available",
        )

    raw_cmd = shlex.split(cmd_str)
    if ctx.sandbox is not None and check.needs_workspace and check.use_sandbox:
        assert ctx.workspace is not None
        argv = build_sandbox_argv(
            ctx.sandbox,
            mode="checker",
            workspace=ctx.workspace,
            run_dir=ctx.run_dir,
            cmd=raw_cmd,
        )
    else:
        argv = raw_cmd

    env = dict(os.environ)
    if ctx.config_env:
        env.update(ctx.config_env)
    env["SIFT_RUN_DIR"] = str(ctx.run_dir)
    env["SIFT_TRIAL"] = ctx.run.trial_id
    if ctx.workspace is not None:
        env["SIFT_WORKSPACE"] = str(ctx.workspace)
    forward_keys = list(dict.fromkeys([*ctx.passthrough_env, *(ctx.config_env or {}).keys()]))
    if forward_keys:
        env["SIFT_PASSTHROUGH_ENV"] = ",".join(forward_keys)

    proc = run_process(argv, cwd=cwd, env=env, timeout_secs=check.timeout_secs)
    ctx.grade_artifacts_dir.mkdir(parents=True, exist_ok=True)
    log_path = ctx.grade_artifacts_dir / f"{check.name}.log"
    log_path.write_text(
        proc.stdout + ("\n--- STDERR ---\n" + proc.stderr if proc.stderr else ""),
        encoding="utf-8",
    )

    if proc.timed_out:
        return CheckResult(
            name=check.name,
            type=check.type,
            layer=check.layer,
            verdict="error",
            notes=f"command timed out after {check.timeout_secs}s",
            metrics={"exit_code": proc.exit_code, "duration_ms": proc.duration_ms},
            details={"log": str(log_path)},
        )

    expect_exit = int(check.config.get("expect_exit", 0))
    reasons: list[str] = []
    if proc.exit_code != expect_exit:
        reasons.append(f"exit_code={proc.exit_code} (expected {expect_exit})")

    stdout_contains = check.config.get("stdout_contains")
    if stdout_contains is not None and str(stdout_contains) not in proc.stdout:
        reasons.append(f"stdout missing {stdout_contains!r}")

    stdout_regex = check.config.get("stdout_regex")
    if stdout_regex is not None and not re.search(str(stdout_regex), proc.stdout):
        reasons.append(f"stdout did not match regex {stdout_regex!r}")

    stderr_not_contains = check.config.get("stderr_not_contains")
    if stderr_not_contains is not None and str(stderr_not_contains) in proc.stderr:
        reasons.append(f"stderr contained forbidden {stderr_not_contains!r}")

    ok = not reasons
    return CheckResult(
        name=check.name,
        type=check.type,
        layer=check.layer,
        verdict="pass" if ok else "fail",
        score=1.0 if ok else 0.0,
        metrics={"exit_code": proc.exit_code, "duration_ms": proc.duration_ms},
        notes="ok" if ok else "; ".join(reasons),
        details={"log": str(log_path), "reasons": reasons},
    )
```

Create `src/sift_eval/checkers/output.py`:

```python
from __future__ import annotations

import json
import re
from typing import Any

from sift_eval.checkers import CheckContext
from sift_eval.models import CheckResult, CheckSpec


def _is_subset(expected: Any, actual: Any) -> bool:
    if isinstance(expected, dict):
        if not isinstance(actual, dict):
            return False
        return all(k in actual and _is_subset(v, actual[k]) for k, v in expected.items())
    if isinstance(expected, list):
        if not isinstance(actual, list) or len(expected) != len(actual):
            return False
        return all(_is_subset(e, a) for e, a in zip(expected, actual))
    return expected == actual


def check_output(check: CheckSpec, ctx: CheckContext) -> CheckResult:
    out_path = ctx.run_dir / "output.txt"
    text = out_path.read_text(encoding="utf-8", errors="replace") if out_path.is_file() else ""
    reasons: list[str] = []

    contains = check.config.get("contains")
    if contains is not None:
        items = [contains] if isinstance(contains, str) else list(contains)
        for sub in items:
            if str(sub) not in text:
                reasons.append(f"output missing {sub!r}")

    not_contains = check.config.get("not_contains")
    if not_contains is not None:
        items = [not_contains] if isinstance(not_contains, str) else list(not_contains)
        for sub in items:
            if str(sub) in text:
                reasons.append(f"output contained forbidden {sub!r}")

    regex = check.config.get("regex")
    if regex is not None and not re.search(str(regex), text):
        reasons.append(f"output did not match regex {regex!r}")

    need_json = bool(check.config.get("json_valid", False)) or "json_subset" in check.config
    parsed: Any = None
    if need_json:
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError as exc:
            reasons.append(f"invalid JSON: {exc.msg}")

    if "json_subset" in check.config and parsed is not None:
        if not _is_subset(check.config["json_subset"], parsed):
            reasons.append("parsed JSON did not satisfy json_subset")

    ok = not reasons
    return CheckResult(
        name=check.name,
        type=check.type,
        layer=check.layer,
        verdict="pass" if ok else "fail",
        score=1.0 if ok else 0.0,
        notes="ok" if ok else "; ".join(reasons),
        details={"reasons": reasons},
    )
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/test_diff_guard.py tests/test_test_truth.py tests/test_command_output.py -v`
Expected: PASS (all tests passing)

- [ ] **Step 5: Commit**

```bash
git add src/sift_eval/checkers/__init__.py src/sift_eval/checkers/diff_guard.py src/sift_eval/checkers/test_truth.py src/sift_eval/checkers/command.py src/sift_eval/checkers/output.py tests/test_diff_guard.py tests/test_test_truth.py tests/test_command_output.py
git commit -m "feat: add diff_guard, test_truth, command, and output deterministic checkers"
```

---

### Task 5: Trajectory Checker & Agent Adapters (`trajectory`, `pydantic_ai`, `trace_parsers`)

**Files:**
- Create: `src/sift_eval/checkers/trajectory.py`
- Modify: `src/sift_eval/checkers/__init__.py` (register `"trajectory"` inside `_ensure_loaded()`)
- Create: `src/sift_eval/adapters/__init__.py`
- Create: `src/sift_eval/adapters/pydantic_ai.py`
- Create: `src/sift_eval/adapters/trace_parsers.py`
- Test: `tests/test_trajectory.py`
- Test: `tests/test_adapters.py`

**Interfaces:**
- Consumes: `sift_eval.models` (`CheckResult`, `CheckSpec`, `TargetOutput`, `TraceRecorder`), `sift_eval.store.read_trace_jsonl`, `sift_eval.checkers.CheckContext`
- Produces:
  - `sift_eval.checkers.trajectory.check_trajectory(check: CheckSpec, ctx: CheckContext) -> CheckResult`
  - `sift_eval.adapters.pydantic_ai.from_pydantic_result(result: Any) -> TargetOutput`
  - `sift_eval.adapters.trace_parsers.parse_agent_output(parser: str, raw_text: str) -> tuple[str, list[dict[str, Any]], dict[str, Any] | None, list[str]]`

- [ ] **Step 1: Write the failing tests in `tests/test_trajectory.py` and `tests/test_adapters.py`**

Create `tests/test_trajectory.py`:

```python
from pathlib import Path

from sift_eval.checkers import CheckContext
from sift_eval.checkers.trajectory import check_trajectory
from sift_eval.models import SCHEMA_VERSION, CheckSpec, RunRecord, TaskSpec
from sift_eval.store import write_trace_jsonl


def _ctx(tmp_path: Path, events: list[dict] | None, *, cost: float = 0.02, ms: int = 500) -> CheckContext:
    run_dir = tmp_path / "run"
    run_dir.mkdir(parents=True, exist_ok=True)
    if events is not None:
        write_trace_jsonl(run_dir / "trace.jsonl", events)
    run = RunRecord(
        schema_version=SCHEMA_VERSION,
        suite="s",
        task="t",
        config="c",
        config_slug="c",
        model="m",
        trial_id="id1",
        started_at="2026-12-21T00:00:00Z",
        finished_at="2026-12-21T00:00:01Z",
        duration_ms=ms,
        status="ok",
        exit_code=0,
        timed_out=False,
        error=None,
        usage={"input_tokens": 100, "output_tokens": 20, "cost_usd": cost},
        workspace=None,
        task_snapshot={},
        config_snapshot={},
    )
    return CheckContext(
        run_dir=run_dir,
        run=run,
        task=TaskSpec(name="t", prompt="p"),
        grade_artifacts_dir=tmp_path / "art",
    )


def test_trajectory_enforces_required_forbidden_order_args_and_budgets(tmp_path: Path):
    events = [
        {"type": "tool_call", "id": "1", "name": "lookup_order", "args": {"order_id": "A1"}, "turn": 1},
        {"type": "tool_result", "id": "1", "name": "lookup_order", "output": {"ok": True}, "is_error": False, "turn": 1},
        {"type": "tool_call", "id": "2", "name": "issue_refund", "args": {"order_id": "A1", "amount": 25}, "turn": 2},
        {"type": "tool_result", "id": "2", "name": "issue_refund", "output": {"done": True}, "is_error": False, "turn": 2},
    ]
    ctx = _ctx(tmp_path / "ok", events)
    chk = CheckSpec(
        name="path",
        type="trajectory",
        layer="behavior",
        config={
            "required_tools": ["lookup_order", "issue_refund"],
            "forbidden_tools": ["delete_account"],
            "ordered_pairs": [["lookup_order", "issue_refund"]],
            "tool_args": [{"tool": "issue_refund", "match": {"order_id": "A1"}}],
            "max_tool_calls": 5,
            "max_turns": 3,
            "max_cost_usd": 0.05,
        },
    )
    assert check_trajectory(chk, ctx).verdict == "pass"

    # Same-turn lookup + refund fails when allow_same_turn is false (default)
    same_turn = [
        {"type": "tool_call", "id": "1", "name": "lookup_order", "args": {"order_id": "A1"}, "turn": 1},
        {"type": "tool_result", "id": "1", "name": "lookup_order", "output": {"ok": True}, "is_error": False, "turn": 1},
        {"type": "tool_call", "id": "2", "name": "issue_refund", "args": {"order_id": "A1"}, "turn": 1},
    ]
    res_same = check_trajectory(chk, _ctx(tmp_path / "same", same_turn))
    assert res_same.verdict == "fail"


def test_trajectory_errors_when_trace_missing_for_tool_rules(tmp_path: Path):
    ctx = _ctx(tmp_path, events=None)
    chk = CheckSpec(
        name="path",
        type="trajectory",
        layer="behavior",
        config={"required_tools": ["lookup_order"]},
    )
    res = check_trajectory(chk, ctx)
    assert res.verdict == "error"
    assert "trace.jsonl" in res.notes
```

Create `tests/test_adapters.py`:

```python
import json
from dataclasses import dataclass

from sift_eval.adapters.pydantic_ai import from_pydantic_result
from sift_eval.adapters.trace_parsers import parse_agent_output


@dataclass
class _Part:
    part_kind: str
    content: object = None
    tool_name: str = ""
    args: object = None
    tool_call_id: str = ""


@dataclass
class _Msg:
    kind: str
    parts: list[_Part]


@dataclass
class _Usage:
    input_tokens: int = 120
    output_tokens: int = 40


class _FakePydanticResult:
    output = "Refund issued."

    def all_messages(self):
        return [
            _Msg("request", [_Part("user-prompt", content="Refund A1")]),
            _Msg(
                "response",
                [
                    _Part(
                        "tool-call",
                        tool_name="lookup_order",
                        args='{"id": "A1"}',
                        tool_call_id="c1",
                    )
                ],
            ),
            _Msg(
                "request",
                [
                    _Part(
                        "tool-return",
                        tool_name="lookup_order",
                        content={"status": "paid"},
                        tool_call_id="c1",
                    )
                ],
            ),
            _Msg("response", [_Part("text", content="Refund issued.")]),
        ]

    def usage(self):
        return _Usage()


def test_from_pydantic_result_extracts_output_trace_and_usage():
    out = from_pydantic_result(_FakePydanticResult())
    assert out.output == "Refund issued."
    assert out.usage == {"input_tokens": 120, "output_tokens": 40}
    kinds = [e["type"] for e in out.trace]
    assert "tool_call" in kinds and "tool_result" in kinds
    tc = next(e for e in out.trace if e["type"] == "tool_call")
    assert tc["name"] == "lookup_order"
    assert tc["args"] == {"id": "A1"}


def test_trace_parsers_handle_claude_codex_pi_and_soft_fallback():
    claude_jsonl = "\n".join(
        [
            json.dumps(
                {
                    "type": "assistant",
                    "message": {
                        "content": [
                            {"type": "tool_use", "id": "t1", "name": "Bash", "input": {"cmd": "ls"}},
                            {"type": "text", "text": "All fixed."},
                        ]
                    },
                }
            ),
            json.dumps(
                {
                    "type": "result",
                    "result": "All fixed.",
                    "total_cost_usd": 0.05,
                    "usage": {"input_tokens": 50, "output_tokens": 10},
                }
            ),
        ]
    )
    text, events, usage, warnings = parse_agent_output("claude", claude_jsonl)
    assert text == "All fixed."
    assert any(e["type"] == "tool_call" and e["name"] == "Bash" for e in events)
    assert usage is not None and usage["cost_usd"] == 0.05
    assert warnings == []

    # Soft fallback on non-JSON output
    text2, events2, usage2, warnings2 = parse_agent_output("pi", "plain text reply")
    assert text2 == "plain text reply"
    assert events2 == []
    assert usage2 is None
    assert len(warnings2) == 1
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/test_trajectory.py tests/test_adapters.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Implement `src/sift_eval/checkers/trajectory.py`, `src/sift_eval/adapters/__init__.py`, `src/sift_eval/adapters/pydantic_ai.py`, and `src/sift_eval/adapters/trace_parsers.py`**

Create `src/sift_eval/checkers/trajectory.py`:

```python
from __future__ import annotations

from typing import Any

from sift_eval.checkers import CheckContext
from sift_eval.checkers.output import _is_subset
from sift_eval.models import CheckResult, CheckSpec
from sift_eval.store import read_trace_jsonl

_TOOL_RULE_KEYS = frozenset(
    {
        "required_tools",
        "forbidden_tools",
        "ordered_pairs",
        "tool_args",
        "max_tool_calls",
        "max_turns",
        "max_tool_errors",
    }
)


def check_trajectory(check: CheckSpec, ctx: CheckContext) -> CheckResult:
    cfg = check.config
    trace_path = ctx.run_dir / "trace.jsonl"
    needs_trace = any(k in cfg for k in _TOOL_RULE_KEYS)

    if needs_trace and not trace_path.is_file():
        return CheckResult(
            name=check.name,
            type=check.type,
            layer=check.layer,
            verdict="error",
            notes="trace.jsonl is missing but trajectory tool/turn rules are configured",
        )

    events = read_trace_jsonl(trace_path) if trace_path.is_file() else []
    calls = [e for e in events if e.get("type") == "tool_call"]
    results = [e for e in events if e.get("type") == "tool_result"]
    result_by_id = {str(r.get("id")): r for r in results if r.get("id") is not None}

    called_names = [str(c.get("name", "")) for c in calls]
    called_set = set(called_names)
    turns = max((int(e.get("turn", 0) or 0) for e in events), default=0)
    tool_errors = sum(1 for r in results if bool(r.get("is_error", False)))

    reasons: list[str] = []

    for req in cfg.get("required_tools", []):
        if str(req) not in called_set:
            reasons.append(f"missing required tool {req!r}")

    for forb in cfg.get("forbidden_tools", []):
        if str(forb) in called_set:
            reasons.append(f"called forbidden tool {forb!r}")

    allow_same_turn = bool(cfg.get("allow_same_turn", False))
    for pair in cfg.get("ordered_pairs", []):
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            return CheckResult(
                name=check.name,
                type=check.type,
                layer=check.layer,
                verdict="error",
                notes=f"Invalid ordered_pairs entry: {pair!r}",
            )
        before_tool, after_tool = str(pair[0]), str(pair[1])
        for idx, call in enumerate(calls):
            if str(call.get("name")) != after_tool:
                continue
            after_turn = int(call.get("turn", 0) or 0)
            satisfied = False
            for prev_idx, prev in enumerate(calls[:idx]):
                if str(prev.get("name")) != before_tool:
                    continue
                prev_res = result_by_id.get(str(prev.get("id")))
                if prev_res is not None and bool(prev_res.get("is_error", False)):
                    continue
                prev_turn = int(prev.get("turn", 0) or 0)
                if allow_same_turn or prev_turn < after_turn:
                    satisfied = True
                    break
            if not satisfied:
                reasons.append(
                    f"tool {after_tool!r} called without prior successful {before_tool!r}"
                )
                break

    for rule in cfg.get("tool_args", []):
        tname = str(rule["tool"])
        expected_args = rule.get("match", {})
        match_all = bool(rule.get("all", False))
        matching_calls = [c for c in calls if str(c.get("name")) == tname]
        if not matching_calls:
            reasons.append(f"tool_args rule for {tname!r} had 0 invocations")
            continue
        checks_passed = [_is_subset(expected_args, c.get("args") or {}) for c in matching_calls]
        if match_all and not all(checks_passed):
            reasons.append(f"not all {tname!r} calls matched args {expected_args!r}")
        elif not match_all and not any(checks_passed):
            reasons.append(f"no {tname!r} call matched args {expected_args!r}")

    if "max_tool_calls" in cfg and len(calls) > int(cfg["max_tool_calls"]):
        reasons.append(f"tool_calls={len(calls)} > max_tool_calls={int(cfg['max_tool_calls'])}")
    if "max_turns" in cfg and turns > int(cfg["max_turns"]):
        reasons.append(f"turns={turns} > max_turns={int(cfg['max_turns'])}")
    if "max_tool_errors" in cfg and tool_errors > int(cfg["max_tool_errors"]):
        reasons.append(f"tool_errors={tool_errors} > max_tool_errors={int(cfg['max_tool_errors'])}")

    cost = (ctx.run.usage or {}).get("cost_usd")
    if "max_cost_usd" in cfg and cost is not None and float(cost) > float(cfg["max_cost_usd"]):
        reasons.append(f"cost_usd={cost} > max_cost_usd={float(cfg['max_cost_usd'])}")
    if "max_duration_ms" in cfg and ctx.run.duration_ms > int(cfg["max_duration_ms"]):
        reasons.append(
            f"duration_ms={ctx.run.duration_ms} > max_duration_ms={int(cfg['max_duration_ms'])}"
        )

    ok = not reasons
    metrics: dict[str, Any] = {
        "tool_calls": len(calls),
        "turns": turns,
        "tool_errors": tool_errors,
        "duration_ms": ctx.run.duration_ms,
    }
    if cost is not None:
        metrics["cost_usd"] = float(cost)

    return CheckResult(
        name=check.name,
        type=check.type,
        layer=check.layer,
        verdict="pass" if ok else "fail",
        score=1.0 if ok else 0.0,
        metrics=metrics,
        notes="trajectory ok" if ok else "; ".join(reasons),
        details={"reasons": reasons, "tools_called": called_names},
    )
```

Create `src/sift_eval/adapters/__init__.py`:

```python
"""Thin optional adapters for Python agent loops and CLI coding agents."""
```

Create `src/sift_eval/adapters/pydantic_ai.py`:

```python
from __future__ import annotations

import json
from typing import Any

from sift_eval.models import TargetOutput, TraceRecorder


def _parse_args(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        try:
            loaded = json.loads(raw)
            if isinstance(loaded, dict):
                return loaded
        except json.JSONDecodeError:
            pass
        return {"raw": raw}
    if hasattr(raw, "args_dict") and callable(raw.args_dict):
        return dict(raw.args_dict())
    return {}


def from_pydantic_result(result: Any) -> TargetOutput:
    """Duck-typed converter from a Pydantic AI RunResult into sift TargetOutput."""
    raw_output = getattr(result, "output", getattr(result, "data", ""))
    if isinstance(raw_output, str):
        output_text = raw_output
    elif hasattr(raw_output, "model_dump_json") and callable(raw_output.model_dump_json):
        output_text = raw_output.model_dump_json()
    else:
        output_text = json.dumps(raw_output, default=str)

    rec = TraceRecorder()
    all_messages_fn = getattr(result, "all_messages", None)
    messages = all_messages_fn() if callable(all_messages_fn) else []

    turn = 0
    for msg in messages:
        kind = getattr(msg, "kind", "")
        if kind == "response":
            turn += 1
        cur_turn = max(turn, 1)
        for part in getattr(msg, "parts", []):
            pkind = getattr(part, "part_kind", "")
            if pkind == "user-prompt":
                rec.message("user", getattr(part, "content", ""), turn=cur_turn)
            elif pkind == "system-prompt":
                rec.message("system", getattr(part, "content", ""), turn=cur_turn)
            elif pkind == "text":
                rec.message("assistant", getattr(part, "content", ""), turn=cur_turn)
            elif pkind == "tool-call":
                rec.tool_call(
                    str(getattr(part, "tool_call_id", "")),
                    str(getattr(part, "tool_name", "")),
                    _parse_args(getattr(part, "args", None)),
                    turn=cur_turn,
                )
            elif pkind in ("tool-return", "retry-prompt"):
                rec.tool_result(
                    str(getattr(part, "tool_call_id", "")),
                    str(getattr(part, "tool_name", "")),
                    getattr(part, "content", ""),
                    is_error=(pkind == "retry-prompt"),
                    turn=cur_turn,
                )

    usage_dict: dict[str, Any] | None = None
    usage_fn = getattr(result, "usage", None)
    if callable(usage_fn):
        u = usage_fn()
        in_tok = int(getattr(u, "input_tokens", getattr(u, "request_tokens", 0)) or 0)
        out_tok = int(getattr(u, "output_tokens", getattr(u, "response_tokens", 0)) or 0)
        usage_dict = {"input_tokens": in_tok, "output_tokens": out_tok}
        rec.usage(input_tokens=in_tok, output_tokens=out_tok)

    return TargetOutput(output=output_text, trace=rec.events, usage=usage_dict)
```

Create `src/sift_eval/adapters/trace_parsers.py`:

```python
from __future__ import annotations

import json
from typing import Any

from sift_eval.models import TraceRecorder


def _parse_json_lines(raw_text: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for line in raw_text.splitlines():
        s = line.strip()
        if not s or not s.startswith("{"):
            continue
        try:
            obj = json.loads(s)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict):
            rows.append(obj)
    return rows


def parse_agent_output(
    parser: str, raw_text: str
) -> tuple[str, list[dict[str, Any]], dict[str, Any] | None, list[str]]:
    """Best-effort CLI agent JSONL parser returning (final_output, trace_events, usage, warnings)."""
    kind = parser.lower().strip()
    if kind in ("", "none"):
        return raw_text, [], None, []

    rows = _parse_json_lines(raw_text)
    if not rows:
        return raw_text, [], None, [f"trace_parser={kind!r}: no JSONL events found; kept raw output"]

    rec = TraceRecorder()
    last_text = ""
    turn = 0
    total_cost: float | None = None
    in_tok = 0
    out_tok = 0

    if kind == "claude":
        for row in rows:
            rtype = row.get("type")
            if rtype == "assistant":
                turn += 1
                msg = row.get("message") or {}
                for block in msg.get("content", []) if isinstance(msg.get("content"), list) else []:
                    btype = block.get("type")
                    if btype == "tool_use":
                        rec.tool_call(
                            str(block.get("id", "")),
                            str(block.get("name", "")),
                            block.get("input") if isinstance(block.get("input"), dict) else {},
                            turn=turn,
                        )
                    elif btype == "text":
                        txt = str(block.get("text", ""))
                        if txt:
                            last_text = txt
                            rec.message("assistant", txt, turn=turn)
            elif rtype == "user":
                msg = row.get("message") or {}
                for block in msg.get("content", []) if isinstance(msg.get("content"), list) else []:
                    if block.get("type") == "tool_result":
                        rec.tool_result(
                            str(block.get("tool_use_id", "")),
                            str(block.get("name", "")),
                            block.get("content", ""),
                            is_error=bool(block.get("is_error", False)),
                            turn=max(turn, 1),
                        )
            elif rtype == "result":
                if isinstance(row.get("result"), str):
                    last_text = row["result"]
                if row.get("total_cost_usd") is not None:
                    total_cost = float(row["total_cost_usd"])
                u = row.get("usage") or {}
                in_tok += int(u.get("input_tokens", 0) or 0)
                out_tok += int(u.get("output_tokens", 0) or 0)

    elif kind == "codex":
        for row in rows:
            rtype = str(row.get("type", ""))
            item = row.get("item") if isinstance(row.get("item"), dict) else row
            itype = str(item.get("type", ""))
            if rtype in ("item.completed", "message") and itype in ("agent_message", "message"):
                turn += 1
                txt = str(item.get("text", item.get("content", "")))
                if txt:
                    last_text = txt
                    rec.message("assistant", txt, turn=turn)
            elif itype in ("command_execution", "tool_call", "function_call"):
                turn = max(turn, 1)
                cid = str(item.get("id", f"codex_{len(rec.events)}"))
                name = str(item.get("name", itype))
                args = item.get("arguments") if isinstance(item.get("arguments"), dict) else {"command": item.get("command", "")}
                rec.tool_call(cid, name, args, turn=turn)
                if "aggregated_output" in item or "output" in item:
                    exit_c = item.get("exit_code", 0)
                    rec.tool_result(
                        cid,
                        name,
                        item.get("aggregated_output", item.get("output", "")),
                        is_error=bool(exit_c not in (0, None)),
                        turn=turn,
                    )
            elif rtype == "turn.completed":
                u = row.get("usage") or {}
                in_tok += int(u.get("input_tokens", 0) or 0)
                out_tok += int(u.get("output_tokens", 0) or 0)

    elif kind == "pi":
        for row in rows:
            rtype = str(row.get("type", ""))
            if rtype == "message_end":
                msg = row.get("message") or {}
                role = str(msg.get("role", ""))
                if role == "assistant":
                    turn += 1
                    for block in msg.get("content", []) if isinstance(msg.get("content"), list) else []:
                        if block.get("type") == "text":
                            txt = str(block.get("text", ""))
                            if txt:
                                last_text = txt
                                rec.message("assistant", txt, turn=turn)
                        elif block.get("type") == "toolCall":
                            rec.tool_call(
                                str(block.get("id", "")),
                                str(block.get("name", "")),
                                block.get("arguments") if isinstance(block.get("arguments"), dict) else {},
                                turn=turn,
                            )
                    u = msg.get("usage") or {}
                    in_tok += int(u.get("input", u.get("inputTokens", 0)) or 0)
                    out_tok += int(u.get("output", u.get("outputTokens", 0)) or 0)
                    cost_obj = u.get("cost")
                    if isinstance(cost_obj, dict) and cost_obj.get("total") is not None:
                        total_cost = (total_cost or 0.0) + float(cost_obj["total"])
                elif role == "toolResult":
                    rec.tool_result(
                        str(msg.get("toolCallId", "")),
                        str(msg.get("toolName", "")),
                        msg.get("content", ""),
                        is_error=bool(msg.get("isError", False)),
                        turn=max(turn, 1),
                    )
    else:
        return raw_text, [], None, [f"Unknown trace_parser {kind!r}; kept raw output"]

    usage: dict[str, Any] | None = None
    if in_tok or out_tok or total_cost is not None:
        usage = {"input_tokens": in_tok, "output_tokens": out_tok}
        if total_cost is not None:
            usage["cost_usd"] = round(total_cost, 10)
        rec.usage(input_tokens=in_tok, output_tokens=out_tok, cost_usd=total_cost)

    final_output = last_text or raw_text
    return final_output, rec.events, usage, []
```

Update `src/sift_eval/checkers/__init__.py` inside `_ensure_loaded()` to also register `trajectory`:

```python
    from sift_eval.checkers.trajectory import check_trajectory

    register_checker("trajectory", check_trajectory)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/test_trajectory.py tests/test_adapters.py -v`
Expected: PASS (all tests passing)

- [ ] **Step 5: Commit**

```bash
git add src/sift_eval/checkers/__init__.py src/sift_eval/checkers/trajectory.py src/sift_eval/adapters/__init__.py src/sift_eval/adapters/pydantic_ai.py src/sift_eval/adapters/trace_parsers.py tests/test_trajectory.py tests/test_adapters.py
git commit -m "feat: add trajectory checker, duck-typed pydantic_ai adapter, and CLI trace parsers"
```

---

### Task 6: System-1 Decision Model Checker (`vertex`, `ollama`, `system_one`)

**Files:**
- Create: `src/sift_eval/checkers/decision_model.py`
- Modify: `src/sift_eval/checkers/__init__.py` (register `"decision_model"` inside `_ensure_loaded()`)
- Test: `tests/test_decision_model.py`

**Interfaces:**
- Consumes: `sift_eval.models` (`CheckResult`, `CheckSpec`), `sift_eval.checkers.CheckContext`, `sift_eval.store.read_trace_jsonl`
- Produces:
  - `sift_eval.checkers.decision_model.check_decision_model(check: CheckSpec, ctx: CheckContext) -> CheckResult`
  - `sift_eval.checkers.decision_model.clear_gcloud_token_cache() -> None`

- [ ] **Step 1: Write the failing tests in `tests/test_decision_model.py`**

```python
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from sift_eval.checkers import CheckContext
from sift_eval.checkers.decision_model import check_decision_model
from sift_eval.models import SCHEMA_VERSION, CheckSpec, RunRecord, TaskSpec


def _start_stub_server(handler_fn):
    received: list[dict] = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            received.append(
                {"path": self.path, "headers": dict(self.headers), "body": body}
            )
            status, resp = handler_fn(self.path, self.headers, body)
            raw = json.dumps(resp).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, format, *args):
            pass

    srv = HTTPServer(("127.0.0.1", 0), Handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, received


def _ctx(tmp_path: Path, *, diff_truncated: bool = False) -> CheckContext:
    run_dir = tmp_path / "run"
    art = tmp_path / "art"
    run_dir.mkdir(parents=True, exist_ok=True)
    art.mkdir(parents=True, exist_ok=True)
    (run_dir / "output.txt").write_text("Patched token expiry check.", encoding="utf-8")
    (run_dir / "diff.patch").write_text("+if expired: return False\n", encoding="utf-8")
    run = RunRecord(
        schema_version=SCHEMA_VERSION,
        suite="s",
        task="t",
        config="c",
        config_slug="c",
        model="m",
        trial_id="id1",
        started_at="2026-12-21T00:00:00Z",
        finished_at="2026-12-21T00:00:01Z",
        duration_ms=10,
        status="ok",
        exit_code=0,
        timed_out=False,
        error=None,
        usage=None,
        workspace={
            "source": "/tmp/x",
            "baseline_tree_sha": "abc",
            "changed_files": {"added": [], "modified": ["a.py"], "deleted": []},
            "has_diff": True,
            "diff_truncated": diff_truncated,
        },
        task_snapshot={},
        config_snapshot={},
    )
    return CheckContext(
        run_dir=run_dir,
        run=run,
        task=TaskSpec(name="t", prompt="Fix auth expiry"),
        grade_artifacts_dir=art,
    )


def test_decision_model_ollama_noul_choice_normalized_score_and_metrics(tmp_path: Path):
    def respond(_path, _headers, _body):
        return 200, {
            "answers": {
                "fixes_bug": {"type": "noul", "noul": 0.92, "confidence": 0.92},
                "verdict_cat": {
                    "type": "choice",
                    "choice": "good",
                    "probabilities": {"good": 0.88, "bad": 0.12},
                    "confidence": 0.88,
                },
                "quality": {
                    "type": "score",
                    "score": 1.80,  # 3 levels (0..2) -> normalized 0.90
                    "probabilities": {"0": 0.02, "1": 0.16, "2": 0.82},
                    "confidence": 0.82,
                },
            },
            "usage": {"input_tokens": 100, "output_tokens": 0},
        }

    srv, received = _start_stub_server(respond)
    try:
        endpoint = f"http://127.0.0.1:{srv.server_address[1]}/v1/systemone"
        chk = CheckSpec(
            name="dm",
            type="decision_model",
            layer="outcome",
            config={
                "provider": "ollama",
                "endpoint": endpoint,
                "model": "pplx-decider-flash",
                "state_fields": ["prompt", "diff", "output"],
                "questions": [
                    {"key": "fixes_bug", "type": "boolean", "instructions": "Fixes bug?"},
                    {
                        "key": "verdict_cat",
                        "type": "choice",
                        "instructions": "Quality?",
                        "criteria": {"good": "solid", "bad": "broken"},
                        "expected": ["good"],
                    },
                    {
                        "key": "quality",
                        "type": "score",
                        "instructions": "Rubric",
                        "criteria": ["none", "partial", "complete"],
                        "pass_above": 0.80,
                        "fail_below": 0.20,
                    },
                ],
            },
        )
        res = check_decision_model(chk, _ctx(tmp_path))
        assert res.verdict == "pass"
        # CheckResult.score is quality pass fraction (3/3 = 1.0), NOT min_confidence (0.82)
        assert res.score == 1.0
        assert res.metrics["min_confidence"] == 0.82
        assert "state" in received[0]["body"]
        assert (tmp_path / "art" / "dm.json").is_file()
    finally:
        srv.shutdown()


def test_decision_model_vertex_payload_safety_block_uncertain_and_truncated_diff(
    tmp_path: Path, monkeypatch
):
    monkeypatch.setenv("TEST_VERTEX_TOKEN", "tok-123")

    def respond(_path, _headers, body):
        if "BLOCK_ME" in body.get("input", ""):
            return 200, {"prompt_feedback": {"block_reason": "safety"}, "answers": {}}
        return 200, {
            "answers": {
                "q1": {"type": "noul", "noul": 0.50, "confidence": 0.50},
            },
            "usage": {"total_input_tokens": 50, "total_output_tokens": 0},
        }

    srv, received = _start_stub_server(respond)
    try:
        endpoint = f"http://127.0.0.1:{srv.server_address[1]}/v1beta1/projects/p1/locations/global/decisions"
        chk = CheckSpec(
            name="vdm",
            type="decision_model",
            layer="outcome",
            config={
                "provider": "vertex",
                "endpoint": endpoint,
                "project": "p1",
                "access_token_env": "TEST_VERTEX_TOKEN",
                "model": "gemini-decision-2",
                "state_fields": ["prompt", "diff"],
                "questions": [
                    {"key": "q1", "type": "boolean", "instructions": "Clear fix?"},
                ],
            },
        )
        res_uncertain = check_decision_model(chk, _ctx(tmp_path / "u"))
        assert res_uncertain.verdict == "uncertain"
        assert received[0]["body"]["input"]
        assert received[0]["headers"]["X-Goog-User-Project"] == "p1"
        assert received[0]["headers"]["Authorization"] == "Bearer tok-123"

        # Truncated diff with "diff" in state_fields -> fail (not error)
        res_trunc = check_decision_model(chk, _ctx(tmp_path / "tr", diff_truncated=True))
        assert res_trunc.verdict == "fail"

        # Safety block -> error (fail closed)
        ctx_block = _ctx(tmp_path / "blk")
        ctx_block = CheckContext(
            run_dir=ctx_block.run_dir,
            run=ctx_block.run,
            task=TaskSpec(name="t", prompt="BLOCK_ME"),
            grade_artifacts_dir=ctx_block.grade_artifacts_dir,
        )
        res_block = check_decision_model(chk, ctx_block)
        assert res_block.verdict == "error"
    finally:
        srv.shutdown()


def test_decision_model_score_requires_at_least_two_criteria(tmp_path: Path):
    chk = CheckSpec(
        name="bad_score",
        type="decision_model",
        layer="outcome",
        config={
            "provider": "ollama",
            "model": "pplx-decider-flash",
            "questions": [
                {"key": "q", "type": "score", "instructions": "x", "criteria": ["only_one"]}
            ],
        },
    )
    res = check_decision_model(chk, _ctx(tmp_path))
    assert res.verdict == "error"
    assert "at least 2" in res.notes
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/test_decision_model.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'sift_eval.checkers.decision_model'`

- [ ] **Step 3: Implement `src/sift_eval/checkers/decision_model.py`**

```python
from __future__ import annotations

import json
import os
import subprocess
import threading
import time
import urllib.error
import urllib.request
from typing import Any

from sift_eval.checkers import CheckContext
from sift_eval.models import CheckResult, CheckSpec
from sift_eval.store import read_trace_jsonl

_VERTEX_HOSTS: dict[str, str] = {
    "global": "aiplatform.googleapis.com",
    "us": "aiplatform.us.rep.googleapis.com",
    "eu": "aiplatform.eu.rep.googleapis.com",
}
_TOKEN_CACHE_TTL_SECS = 45 * 60
_token_lock = threading.Lock()
_cached_gcloud_token: tuple[str, float] | None = None


def clear_gcloud_token_cache() -> None:
    global _cached_gcloud_token
    with _token_lock:
        _cached_gcloud_token = None


def _get_gcloud_access_token() -> str:
    global _cached_gcloud_token
    now = time.monotonic()
    with _token_lock:
        if _cached_gcloud_token is not None:
            tok, expires_at = _cached_gcloud_token
            if now < expires_at:
                return tok
    res = subprocess.run(
        ["gcloud", "auth", "print-access-token"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=15,
        check=False,
    )
    if res.returncode != 0 or not res.stdout.strip():
        raise RuntimeError(f"gcloud auth print-access-token failed: {res.stderr.strip()}")
    token = res.stdout.strip()
    with _token_lock:
        _cached_gcloud_token = (token, now + _TOKEN_CACHE_TTL_SECS)
    return token


def _truncate_text(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    marker = "\n... [truncated] ...\n"
    keep = max(0, max_chars - len(marker))
    head = keep // 2
    tail = keep - head
    return text[:head] + marker + (text[-tail:] if tail else "")


def _format_trace_summary(ctx: CheckContext) -> str:
    events = read_trace_jsonl(ctx.run_dir / "trace.jsonl")
    lines: list[str] = []
    for e in events:
        et = e.get("type")
        if et == "tool_call":
            lines.append(f"- call {e.get('name')}({json.dumps(e.get('args', {}), sort_keys=True)})")
        elif et == "tool_result":
            err = " [ERROR]" if e.get("is_error") else ""
            out = str(e.get("output", ""))[:300]
            lines.append(f"  -> {e.get('name')}{err}: {out}")
        elif et == "message" and e.get("role") == "assistant":
            lines.append(f"- assistant: {str(e.get('content', ''))[:300]}")
    return "\n".join(lines)


def _build_state_text(ctx: CheckContext, fields: list[str], max_chars: int) -> str:
    parts: list[str] = []
    for f in fields:
        if f == "prompt":
            parts.append(f"### Prompt\n{ctx.task.prompt}")
        elif f == "output":
            p = ctx.run_dir / "output.txt"
            txt = p.read_text(encoding="utf-8", errors="replace") if p.is_file() else ""
            parts.append(f"### Output\n{txt}")
        elif f == "diff":
            p = ctx.run_dir / "diff.patch"
            txt = p.read_text(encoding="utf-8", errors="replace") if p.is_file() else ""
            parts.append(f"### Diff\n{txt}")
        elif f == "trace_summary":
            parts.append(f"### Trace Summary\n{_format_trace_summary(ctx)}")
        elif f == "expected":
            parts.append(f"### Expected\n{json.dumps(ctx.task.expected, indent=2, sort_keys=True)}")
    return _truncate_text("\n\n".join(parts), max_chars)


def _build_wire_questions(questions: list[dict[str, Any]]) -> tuple[dict[str, Any], str | None]:
    wire: dict[str, Any] = {}
    for q in questions:
        key = str(q.get("key", ""))
        qtype = str(q.get("type", ""))
        instructions = str(q.get("instructions", ""))
        if not key or not qtype or not instructions:
            return {}, f"Question missing key/type/instructions: {q!r}"
        if qtype in ("boolean", "noul"):
            entry: dict[str, Any] = {"type": "noul", "instructions": instructions}
            if "criteria" in q:
                entry["criteria"] = q["criteria"]
            wire[key] = entry
        elif qtype == "choice":
            criteria = q.get("criteria")
            if not isinstance(criteria, dict) or len(criteria) < 2:
                return {}, f"choice question {key!r} requires criteria dict with at least 2 options"
            wire[key] = {"type": "choice", "instructions": instructions, "criteria": criteria}
        elif qtype == "score":
            criteria = q.get("criteria")
            if not isinstance(criteria, list) or len(criteria) < 2:
                return {}, f"score question {key!r} requires criteria list with at least 2 levels"
            wire[key] = {"type": "score", "instructions": instructions, "criteria": criteria}
        else:
            return {}, f"Unsupported decision question type: {qtype!r}"
    return wire, None


def _evaluate_answer(q: dict[str, Any], ans: Any) -> dict[str, Any]:
    key = str(q["key"])
    qtype = str(q["type"])
    if not isinstance(ans, dict):
        return {"key": key, "verdict": "error", "reason": "missing or non-object answer"}
    if ans.get("type") == "refusal":
        return {"key": key, "verdict": "error", "reason": "model returned refusal", "raw": ans}

    if qtype in ("boolean", "noul"):
        raw_p = ans.get("noul")
        if raw_p is None or not isinstance(raw_p, (int, float)):
            return {"key": key, "verdict": "error", "reason": "missing numeric 'noul'", "raw": ans}
        p = float(raw_p)
        pass_above = float(q.get("pass_above", 0.80))
        fail_below = float(q.get("fail_below", 0.20))
        conf = float(ans.get("confidence", max(p, 1.0 - p)))
        if p >= pass_above:
            verdict = "pass"
        elif p <= fail_below:
            verdict = "fail"
        else:
            verdict = "uncertain"
        return {"key": key, "verdict": verdict, "probability": p, "confidence": conf, "raw": ans}

    if qtype == "choice":
        chosen = ans.get("choice")
        probs = ans.get("probabilities") if isinstance(ans.get("probabilities"), dict) else {}
        raw_p = probs.get(chosen) if chosen in probs else ans.get("confidence")
        if chosen is None or raw_p is None or not isinstance(raw_p, (int, float)):
            return {"key": key, "verdict": "error", "reason": "missing choice or probability", "raw": ans}
        p = float(raw_p)
        min_conf = float(q.get("min_confidence", 0.75))
        expected_raw = q.get("expected", [])
        expected = [expected_raw] if isinstance(expected_raw, str) else [str(x) for x in expected_raw]
        if p < min_conf:
            verdict = "uncertain"
        elif str(chosen) in expected:
            verdict = "pass"
        else:
            verdict = "fail"
        return {"key": key, "verdict": verdict, "choice": str(chosen), "confidence": p, "raw": ans}

    if qtype == "score":
        raw_score = ans.get("score")
        criteria = q["criteria"]
        if raw_score is None or not isinstance(raw_score, (int, float)):
            return {"key": key, "verdict": "error", "reason": "missing numeric 'score'", "raw": ans}
        norm = float(raw_score) / float(len(criteria) - 1)
        probs = ans.get("probabilities") if isinstance(ans.get("probabilities"), dict) else {}
        if isinstance(ans.get("confidence"), (int, float)):
            conf = float(ans["confidence"])
        elif probs:
            conf = max(float(v) for v in probs.values())
        else:
            return {"key": key, "verdict": "error", "reason": "missing score confidence/probabilities", "raw": ans}
        pass_above = float(q.get("pass_above", 0.80))
        fail_below = float(q.get("fail_below", 0.20))
        min_conf = float(q.get("min_confidence", 0.75))
        if conf < min_conf:
            verdict = "uncertain"
        elif norm >= pass_above:
            verdict = "pass"
        elif norm <= fail_below:
            verdict = "fail"
        else:
            verdict = "uncertain"
        return {
            "key": key,
            "verdict": verdict,
            "normalized_score": norm,
            "raw_score": float(raw_score),
            "confidence": conf,
            "raw": ans,
        }

    return {"key": key, "verdict": "error", "reason": f"unknown type {qtype!r}"}


def _resolve_request(
    cfg: dict[str, Any], state_text: str, wire_questions: dict[str, Any]
) -> tuple[str, dict[str, str], dict[str, Any]]:
    provider = str(cfg.get("provider", "ollama")).lower()
    headers: dict[str, str] = {"Content-Type": "application/json"}

    if provider == "vertex":
        project = str(cfg.get("project") or os.environ.get("GOOGLE_CLOUD_PROJECT", "")).strip()
        if not project:
            raise RuntimeError("vertex provider requires 'project' or GOOGLE_CLOUD_PROJECT")
        location = str(cfg.get("location", "global")).strip()
        endpoint = str(cfg.get("endpoint", "")).strip()
        if not endpoint:
            host = _VERTEX_HOSTS.get(location)
            if host is None:
                raise RuntimeError(
                    f"Unsupported vertex Decisions location {location!r}; use global, us, or eu"
                )
            endpoint = f"https://{host}/v1beta1/projects/{project}/locations/{location}/decisions"
        token_env = cfg.get("access_token_env")
        if token_env:
            token = os.environ.get(str(token_env), "").strip()
            if not token:
                raise RuntimeError(f"Missing vertex access token env var {token_env!r}")
        else:
            token = _get_gcloud_access_token()
        headers["Authorization"] = f"Bearer {token}"
        headers["X-Goog-User-Project"] = project
        model = str(cfg.get("model", "gemini-decision-2"))
        payload = {"model": model, "input": state_text, "questions": wire_questions}
        return endpoint, headers, payload

    if provider == "ollama":
        endpoint = str(cfg.get("endpoint", "http://localhost:11434/v1/systemone"))
        model = str(cfg.get("model", "pplx-decider-flash"))
        payload = {"model": model, "state": state_text, "questions": wire_questions}
        return endpoint, headers, payload

    if provider == "system_one":
        endpoint = str(cfg.get("endpoint", "")).strip()
        if not endpoint:
            raise RuntimeError("system_one provider requires explicit 'endpoint'")
        api_key_env = cfg.get("api_key_env")
        if api_key_env:
            key = os.environ.get(str(api_key_env), "").strip()
            if not key:
                raise RuntimeError(f"Missing API key env var {api_key_env!r}")
            headers["Authorization"] = f"Bearer {key}"
        model = str(cfg.get("model", ""))
        if not model:
            raise RuntimeError("system_one provider requires 'model'")
        payload = {"model": model, "state": state_text, "questions": wire_questions}
        return endpoint, headers, payload

    raise RuntimeError(f"Unsupported decision_model provider: {provider!r}")


def check_decision_model(check: CheckSpec, ctx: CheckContext) -> CheckResult:
    cfg = check.config
    state_fields = [str(f) for f in cfg.get("state_fields", ["prompt", "output"])]
    if "diff" in state_fields and (ctx.run.workspace or {}).get("diff_truncated"):
        return CheckResult(
            name=check.name,
            type=check.type,
            layer=check.layer,
            verdict="fail",
            score=0.0,
            notes="Agent diff truncated (exceeded max_diff_bytes cap)",
            details={"diff_truncated": True},
        )

    questions = list(cfg.get("questions", []))
    if not questions or len(questions) > 50:
        return CheckResult(
            name=check.name,
            type=check.type,
            layer=check.layer,
            verdict="error",
            notes="decision_model requires between 1 and 50 questions",
        )
    wire_questions, err = _build_wire_questions(questions)
    if err is not None:
        return CheckResult(
            name=check.name, type=check.type, layer=check.layer, verdict="error", notes=err
        )

    max_chars = int(cfg.get("max_state_chars", 32000))
    state_text = _build_state_text(ctx, state_fields, max_chars)

    try:
        endpoint, headers, payload = _resolve_request(cfg, state_text, wire_questions)
        req = urllib.request.Request(
            endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=check.timeout_secs) as resp:
            raw_body = resp.read().decode("utf-8")
            data = json.loads(raw_body)
    except (RuntimeError, urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
        return CheckResult(
            name=check.name,
            type=check.type,
            layer=check.layer,
            verdict="error",
            notes=f"decision_model request failed: {exc}",
        )

    ctx.grade_artifacts_dir.mkdir(parents=True, exist_ok=True)
    art_path = ctx.grade_artifacts_dir / f"{check.name}.json"
    art_path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    # Fail closed on Vertex safety blocks
    pf = data.get("prompt_feedback") if isinstance(data, dict) else None
    if isinstance(pf, dict) and pf.get("block_reason"):
        return CheckResult(
            name=check.name,
            type=check.type,
            layer=check.layer,
            verdict="error",
            notes=f"decision_model input blocked: {pf.get('block_reason')}",
            details={"prompt_feedback": pf, "artifact": str(art_path)},
        )

    answers = data.get("answers") if isinstance(data, dict) else None
    if not isinstance(answers, dict):
        return CheckResult(
            name=check.name,
            type=check.type,
            layer=check.layer,
            verdict="error",
            notes="decision_model response missing 'answers' object",
            details={"artifact": str(art_path)},
        )

    per_q: dict[str, dict[str, Any]] = {}
    verdicts: list[str] = []
    confidences: list[float] = []
    for q in questions:
        k = str(q["key"])
        res_q = _evaluate_answer(q, answers.get(k))
        per_q[k] = res_q
        verdicts.append(res_q["verdict"])
        if isinstance(res_q.get("confidence"), (int, float)):
            confidences.append(float(res_q["confidence"]))

    if "error" in verdicts:
        combined = "error"
    elif "fail" in verdicts:
        combined = "fail"
    elif "uncertain" in verdicts:
        combined = "uncertain"
    else:
        combined = "pass"

    passed_q = sum(1 for v in verdicts if v == "pass")
    quality_score = passed_q / len(verdicts)
    metrics: dict[str, Any] = {
        "questions_passed": passed_q,
        "questions_total": len(verdicts),
    }
    if confidences:
        metrics["min_confidence"] = min(confidences)
    usage = data.get("usage") if isinstance(data, dict) else None
    if isinstance(usage, dict):
        in_tok = usage.get("input_tokens", usage.get("total_input_tokens"))
        if isinstance(in_tok, int):
            metrics["judge_input_tokens"] = in_tok
        if isinstance(usage.get("cost"), (int, float)):
            metrics["judge_cost_usd"] = float(usage["cost"])

    return CheckResult(
        name=check.name,
        type=check.type,
        layer=check.layer,
        verdict=combined,
        score=quality_score,
        metrics=metrics,
        notes=f"{passed_q}/{len(verdicts)} questions passed ({combined})",
        details={"questions": per_q, "artifact": str(art_path)},
    )
```

Update `src/sift_eval/checkers/__init__.py` inside `_ensure_loaded()` to also register `decision_model`:

```python
    from sift_eval.checkers.decision_model import check_decision_model

    register_checker("decision_model", check_decision_model)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/test_decision_model.py -v`
Expected: PASS (all tests passing)

- [ ] **Step 5: Commit**

```bash
git add src/sift_eval/checkers/__init__.py src/sift_eval/checkers/decision_model.py tests/test_decision_model.py
git commit -m "feat: add decision_model checker for Vertex AI, Ollama, and System-One endpoints"
```

---

### Task 7: Grader Pipeline, `exec` Checker Bridge & Shared Workspace Materialization

**Files:**
- Create: `src/sift_eval/grader.py`
- Test: `tests/test_grader.py`

**Interfaces:**
- Consumes: `sift_eval.models`, `sift_eval.store`, `sift_eval.workspace`, `sift_eval.proc`, `sift_eval.checkers`
- Produces (`sift_eval.grader`):
  - `GradeSummary(graded: int, skipped_current: int, stale_detected: int, skipped_infra: int, results: list[tuple[Path, GradeRecord]])`
  - `grade_run(run_dir: Path, run: RunRecord, task: TaskSpec, grader: GraderSpec, *, sandbox: Path | None = None, passthrough_env: Sequence[str] = (), config_env: Mapping[str, str] | None = None, regrade: bool = False) -> tuple[GradeRecord, str]` (status string: `"graded"` | `"current"` | `"stale"`)
  - `grade_suite(suite: SuiteSpec, *, grader_name: str | None = None, tasks: Sequence[str] | None = None, configs: Sequence[str] | None = None, regrade: bool = False, jobs: int = 1) -> GradeSummary`

- [ ] **Step 1: Write the failing tests in `tests/test_grader.py`**

```python
import json
import os
import stat
import sys
from pathlib import Path

from sift_eval.grader import grade_run
from sift_eval.models import (
    SCHEMA_VERSION,
    CheckSpec,
    GraderSpec,
    RunRecord,
    TaskSpec,
)
from sift_eval.store import atomic_write_json, read_grade


def _make_run(tmp_path: Path, *, status: str = "ok", output: str = "hello") -> tuple[Path, RunRecord]:
    rdir = tmp_path / "trial1"
    rdir.mkdir(parents=True)
    (rdir / "output.txt").write_text(output, encoding="utf-8")
    run = RunRecord(
        schema_version=SCHEMA_VERSION,
        suite="s",
        task="t1",
        config="c",
        config_slug="c",
        model="m",
        trial_id="t1",
        started_at="2026-12-21T00:00:00Z",
        finished_at="2026-12-21T00:00:01Z",
        duration_ms=100,
        status=status,
        exit_code=0 if status == "ok" else 1,
        timed_out=False,
        error=None,
        usage=None,
        workspace=None,
        task_snapshot={"name": "t1"},
        config_snapshot={"name": "c", "ignore_globs": []},
    )
    atomic_write_json(rdir / "run.json", run.to_dict())
    return rdir, run


def test_grader_short_circuits_required_and_supports_exec_json_and_exit_fallback(tmp_path: Path):
    exec_json = tmp_path / "chk_json.py"
    exec_json.write_text(
        f"#!{sys.executable}\n"
        "import json\n"
        "print(json.dumps({'verdict': 'fail', 'score': 0.0, 'notes': 'nope'}))\n"
    )
    exec_json.chmod(exec_json.stat().st_mode | stat.S_IEXEC)

    rdir, run = _make_run(tmp_path, output="hello")
    task = TaskSpec(name="t1", prompt="p")
    grader = GraderSpec(
        name="default",
        checks=(
            CheckSpec(name="first", type="exec", layer="behavior", required=True, config={"cmd": str(exec_json)}),
            CheckSpec(name="second", type="output", layer="outcome", config={"contains": "hello"}),
        ),
    )

    grade, action = grade_run(rdir, run, task, grader)
    assert action == "graded"
    assert grade.verdict == "fail"
    assert grade.checks[0].verdict == "fail"
    assert grade.checks[1].verdict == "skipped"
    assert read_grade(rdir, "default") == grade

    # Second call without regrade reports current
    _, action2 = grade_run(rdir, run, task, grader)
    assert action2 == "current"

    # Modifying exec script marks grade stale
    exec_json.write_text(
        f"#!{sys.executable}\n"
        "import json\n"
        "print(json.dumps({'verdict': 'pass', 'score': 1.0, 'notes': 'now ok'}))\n"
    )
    _, action3 = grade_run(rdir, run, task, grader, regrade=False)
    assert action3 == "stale"

    grade4, action4 = grade_run(rdir, run, task, grader, regrade=True)
    assert action4 == "graded"
    assert grade4.verdict == "pass"


def test_agent_error_always_grades_fail_even_when_checker_errors(tmp_path: Path):
    rdir, run = _make_run(tmp_path, status="agent_error", output="timed out")
    task = TaskSpec(name="t1", prompt="p")
    # trajectory check with required_tools on missing trace.jsonl returns "error"
    grader = GraderSpec(
        name="default",
        checks=(
            CheckSpec(
                name="traj",
                type="trajectory",
                layer="behavior",
                config={"required_tools": ["read_file"]},
            ),
        ),
    )
    grade, action = grade_run(rdir, run, task, grader)
    assert action == "graded"
    # Precedence rule: agent_error ALWAYS grades fail (never drops out of pass-rate n)
    assert grade.verdict == "fail"
    assert grade.checks[0].verdict == "error"
    assert "traj" in grade.checker_errors
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/test_grader.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'sift_eval.grader'`

- [ ] **Step 3: Implement `src/sift_eval/grader.py`**

```python
from __future__ import annotations

import json
import os
import shlex
import shutil
from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sift_eval.checkers import CheckContext, run_builtin_check
from sift_eval.models import (
    DEFAULT_IGNORE_GLOBS,
    SCHEMA_VERSION,
    CheckResult,
    CheckSpec,
    GradeRecord,
    GraderSpec,
    RunRecord,
    SuiteSpec,
    TaskSpec,
)
from sift_eval.proc import build_sandbox_argv, run_process
from sift_eval.store import (
    compute_grader_hash,
    discover_runs,
    read_grade,
    utc_now_iso,
    write_grade,
)
from sift_eval.workspace import MaterializeError, materialize_for_grading


@dataclass
class GradeSummary:
    graded: int
    skipped_current: int
    stale_detected: int
    skipped_infra: int
    results: list[tuple[Path, GradeRecord]]


def _run_exec_check(check: CheckSpec, ctx: CheckContext) -> CheckResult:
    cmd_str = str(check.config.get("cmd", "")).strip()
    if not cmd_str:
        return CheckResult(
            name=check.name,
            type=check.type,
            layer=check.layer,
            verdict="error",
            notes="exec check missing 'cmd'",
        )
    if check.needs_workspace and ctx.workspace is None:
        return CheckResult(
            name=check.name,
            type=check.type,
            layer=check.layer,
            verdict="error",
            notes="exec check has needs_workspace=true but no workspace is available",
        )

    cwd = ctx.workspace if (check.needs_workspace and ctx.workspace is not None) else ctx.run_dir
    raw_cmd = shlex.split(cmd_str)
    if ctx.sandbox is not None and check.needs_workspace and check.use_sandbox:
        assert ctx.workspace is not None
        argv = build_sandbox_argv(
            ctx.sandbox,
            mode="checker",
            workspace=ctx.workspace,
            run_dir=ctx.run_dir,
            cmd=raw_cmd,
        )
    else:
        argv = raw_cmd

    env = dict(os.environ)
    if ctx.config_env:
        env.update(ctx.config_env)
    env["SIFT_RUN_DIR"] = str(ctx.run_dir)
    env["SIFT_GRADE_DIR"] = str(ctx.grade_artifacts_dir.parent)
    env["SIFT_TRIAL"] = ctx.run.trial_id
    env["SIFT_TASK_JSON"] = json.dumps(ctx.task.to_dict(), sort_keys=True)
    env["SIFT_CHECK_JSON"] = json.dumps(check.to_dict(), sort_keys=True)
    if ctx.workspace is not None:
        env["SIFT_WORKSPACE"] = str(ctx.workspace)
    forward_keys = list(dict.fromkeys([*ctx.passthrough_env, *(ctx.config_env or {}).keys()]))
    if forward_keys:
        env["SIFT_PASSTHROUGH_ENV"] = ",".join(forward_keys)

    proc = run_process(argv, cwd=cwd, env=env, timeout_secs=check.timeout_secs)
    if proc.timed_out:
        return CheckResult(
            name=check.name,
            type=check.type,
            layer=check.layer,
            verdict="error",
            notes=f"exec checker timed out after {check.timeout_secs}s",
        )

    stdout = proc.stdout.strip()
    if stdout:
        try:
            payload = json.loads(stdout)
            if isinstance(payload, dict) and payload.get("verdict") in (
                "pass",
                "fail",
                "uncertain",
                "error",
            ):
                return CheckResult(
                    name=check.name,
                    type=check.type,
                    layer=check.layer,
                    verdict=str(payload["verdict"]),
                    score=payload.get("score"),
                    metrics=dict(payload.get("metrics", {})),
                    notes=str(payload.get("notes", "")),
                    details=dict(payload.get("details", {})),
                )
        except json.JSONDecodeError:
            pass

    verdict = "pass" if proc.exit_code == 0 else "fail"
    notes = stdout or proc.stderr.strip() or f"exit_code={proc.exit_code}"
    return CheckResult(
        name=check.name,
        type=check.type,
        layer=check.layer,
        verdict=verdict,
        score=1.0 if verdict == "pass" else 0.0,
        metrics={"exit_code": proc.exit_code},
        notes=notes[:1000],
    )


def _combine_grade_verdict(run_status: str, checks: list[CheckResult]) -> tuple[str, list[str]]:
    checker_errors = [c.name for c in checks if c.verdict == "error"]
    if run_status == "agent_error":
        return "fail", checker_errors
    if checker_errors:
        return "error", checker_errors
    if any(c.verdict == "fail" for c in checks):
        return "fail", []
    if any(c.verdict == "uncertain" for c in checks):
        return "uncertain", []
    return "pass", []


def grade_run(
    run_dir: Path,
    run: RunRecord,
    task: TaskSpec,
    grader: GraderSpec,
    *,
    sandbox: Path | None = None,
    passthrough_env: Sequence[str] = (),
    config_env: Mapping[str, str] | None = None,
    regrade: bool = False,
) -> tuple[GradeRecord, str]:
    grader_hash, hash_inputs = compute_grader_hash(grader, task_overlay=task.overlay)
    existing = read_grade(run_dir, grader.name)
    if existing is not None and not regrade:
        if existing.grader_hash == grader_hash:
            return existing, "current"
        return existing, "stale"

    grade_dir = run_dir / "grades" / grader.name
    if regrade and grade_dir.exists():
        shutil.rmtree(grade_dir)
    artifacts_dir = grade_dir / "artifacts"
    artifacts_dir.mkdir(parents=True, exist_ok=True)

    materialized_ws: Path | None = None
    materialize_err: str | None = None
    diff_truncated = bool((run.workspace or {}).get("diff_truncated", False))

    results: list[CheckResult] = []
    short_circuited = False

    try:
        for chk in grader.checks:
            if short_circuited:
                results.append(
                    CheckResult(
                        name=chk.name,
                        type=chk.type,
                        layer=chk.layer,
                        verdict="skipped",
                        notes="skipped after required check failure",
                    )
                )
                continue

            ws_for_check: Path | None = None
            if chk.needs_workspace:
                if diff_truncated:
                    res = CheckResult(
                        name=chk.name,
                        type=chk.type,
                        layer=chk.layer,
                        verdict="fail",
                        score=0.0,
                        notes="Agent diff truncated (exceeded max_diff_bytes cap)",
                        details={"diff_truncated": True},
                    )
                    results.append(res)
                    if chk.required:
                        short_circuited = True
                    continue
                if materialized_ws is None and materialize_err is None:
                    ws_meta = run.workspace or {}
                    src = ws_meta.get("source")
                    base_sha = ws_meta.get("baseline_tree_sha")
                    if not src or not base_sha:
                        materialize_err = "Run has no recorded workspace/baseline_tree_sha"
                    else:
                        ignore_globs = tuple(
                            run.config_snapshot.get("ignore_globs", DEFAULT_IGNORE_GLOBS)
                        )
                        try:
                            materialized_ws = materialize_for_grading(
                                str(src),
                                str(base_sha),
                                ignore_globs,
                                run_dir / "diff.patch",
                                overlay_dir=task.overlay,
                            )
                        except MaterializeError as exc:
                            materialize_err = str(exc)
                if materialize_err is not None:
                    res = CheckResult(
                        name=chk.name,
                        type=chk.type,
                        layer=chk.layer,
                        verdict="error",
                        notes=materialize_err,
                    )
                    results.append(res)
                    if chk.required:
                        short_circuited = True
                    continue
                ws_for_check = materialized_ws

            ctx = CheckContext(
                run_dir=run_dir,
                run=run,
                task=task,
                grade_artifacts_dir=artifacts_dir,
                workspace=ws_for_check,
                sandbox=sandbox,
                passthrough_env=passthrough_env,
                config_env=config_env,
            )
            if chk.type == "exec":
                res = _run_exec_check(chk, ctx)
            else:
                res = run_builtin_check(chk, ctx)
            results.append(res)
            if chk.required and res.verdict in ("fail", "error"):
                short_circuited = True
    finally:
        if materialized_ws is not None:
            shutil.rmtree(materialized_ws, ignore_errors=True)

    verdict, checker_errors = _combine_grade_verdict(run.status, results)
    grade = GradeRecord(
        schema_version=SCHEMA_VERSION,
        grader=grader.name,
        grader_hash=grader_hash,
        hash_inputs=hash_inputs,
        verdict=verdict,
        graded_at=utc_now_iso(),
        run_status=run.status,
        checks=results,
        checker_errors=checker_errors,
    )
    write_grade(run_dir, grader, grade)
    return grade, "graded"


def grade_suite(
    suite: SuiteSpec,
    *,
    grader_name: str | None = None,
    tasks: Sequence[str] | None = None,
    configs: Sequence[str] | None = None,
    regrade: bool = False,
    jobs: int = 1,
) -> GradeSummary:
    gname = grader_name or suite.default_grader
    if gname not in suite.graders:
        raise KeyError(f"Unknown grader {gname!r} in suite {suite.name!r}")
    grader = suite.graders[gname]

    runs, _ = discover_runs(suite.runs_dir, suite.name, tasks=tasks, configs=configs)
    to_grade: list[tuple[Path, RunRecord, TaskSpec]] = []
    skipped_infra = 0
    for rdir, run in runs:
        if run.status == "infra_error":
            skipped_infra += 1
            continue
        task = suite.tasks.get(run.task) or TaskSpec(
            name=run.task,
            prompt=str(run.task_snapshot.get("prompt", "")),
            workspace=run.task_snapshot.get("workspace"),
            immutable_paths=tuple(run.task_snapshot.get("immutable_paths", [])),
            overlay=Path(run.task_snapshot["overlay"])
            if run.task_snapshot.get("overlay")
            else None,
            tags=tuple(run.task_snapshot.get("tags", [])),
            expected=dict(run.task_snapshot.get("expected", {})),
        )
        to_grade.append((rdir, run, task))

    def _one(item: tuple[Path, RunRecord, TaskSpec]) -> tuple[Path, GradeRecord, str]:
        rdir, run, task = item
        cfg = suite.configs.get(run.config)
        sandbox = cfg.sandbox if cfg is not None else None
        passthrough = cfg.passthrough_env if cfg is not None else ()
        cfg_env = cfg.env if cfg is not None else None
        grade, action = grade_run(
            rdir,
            run,
            task,
            grader,
            sandbox=sandbox,
            passthrough_env=passthrough,
            config_env=cfg_env,
            regrade=regrade,
        )
        return rdir, grade, action

    graded = 0
    skipped_current = 0
    stale_detected = 0
    out_results: list[tuple[Path, GradeRecord]] = []

    if jobs <= 1:
        for item in to_grade:
            rdir, grade, action = _one(item)
            out_results.append((rdir, grade))
            if action == "graded":
                graded += 1
            elif action == "current":
                skipped_current += 1
            elif action == "stale":
                stale_detected += 1
    else:
        with ThreadPoolExecutor(max_workers=jobs) as pool:
            futs = [pool.submit(_one, item) for item in to_grade]
            for fut in as_completed(futs):
                rdir, grade, action = fut.result()
                out_results.append((rdir, grade))
                if action == "graded":
                    graded += 1
                elif action == "current":
                    skipped_current += 1
                elif action == "stale":
                    stale_detected += 1

    return GradeSummary(
        graded=graded,
        skipped_current=skipped_current,
        stale_detected=stale_detected,
        skipped_infra=skipped_infra,
        results=out_results,
    )
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/test_grader.py -v`
Expected: PASS (all tests passing)

- [ ] **Step 5: Commit**

```bash
git add src/sift_eval/grader.py tests/test_grader.py
git commit -m "feat: add grader pipeline, exec checker bridge, and workspace materialization"
```

---

### Task 8: Runner Engine, Sandbox Wrapping, `-n` Round-Robin Scheduler & Python `run_suite`

**Files:**
- Create: `src/sift_eval/runner.py`
- Modify: `src/sift_eval/__init__.py`
- Test: `tests/test_runner.py`

**Interfaces:**
- Consumes: `sift_eval.models`, `sift_eval.proc`, `sift_eval.store`, `sift_eval.workspace`, `sift_eval.adapters.trace_parsers`, `sift_eval.grader`
- Produces (`sift_eval.runner`, re-exported from `sift_eval`):
  - `RunSummary(executed: int, ok: int, agent_error: int, infra_error: int, graded: int, runs: list[tuple[Path, RunRecord]])`
  - `run_suite(suite_dir: Path | str, *, configs: Sequence[str] | None = None, tasks: Sequence[str] | None = None, models: Sequence[str] | None = None, n: int | None = None, jobs: int = 1, grade: str | None = None, runs_dir: Path | str | None = None, target: Callable[[dict[str, Any], TrialContext], Any] | None = None) -> RunSummary`

- [ ] **Step 1: Write the failing tests in `tests/test_runner.py`**

```python
import asyncio
import os
import stat
import sys
from pathlib import Path

from sift_eval import InfraError, TargetOutput, TrialContext, run_suite
from sift_eval.store import discover_runs, read_grade


def _make_suite(tmp_path: Path, runner_code: str, *, timeout_secs: float = 10.0) -> Path:
    suite = tmp_path / "evals"
    (suite / "tasks").mkdir(parents=True)
    (suite / "configs").mkdir()
    (suite / "graders").mkdir()
    fx = tmp_path / "fixture"
    fx.mkdir()
    (fx / "a.txt").write_text("base\n")

    runner = suite / "run.py"
    runner.write_text(f"#!{sys.executable}\n{runner_code}\n")
    runner.chmod(runner.stat().st_mode | stat.S_IEXEC)

    (suite / "eval.toml").write_text('name = "demo"\ndefault_config = "default"\ndefault_grader = "default"\n')
    (suite / "tasks" / "t1.toml").write_text(f'name = "t1"\nprompt = "p1"\nworkspace = "{fx}"\n')
    (suite / "tasks" / "t2.toml").write_text(f'name = "t2"\nprompt = "p2"\nworkspace = "{fx}"\n')
    (suite / "configs" / "default.toml").write_text(
        f'name = "default"\nrunner = "./run.py"\ntimeout_secs = {timeout_secs}\ninherit_env = false\npassthrough_env = ["KEEP_ME"]\n'
    )
    (suite / "graders" / "default.toml").write_text(
        'name = "default"\n[[checks]]\nname = "out"\ntype = "output"\ncontains = "done"\n'
    )
    return suite


def test_runner_exit_codes_diff_on_agent_error_and_top_up(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("KEEP_ME", "yes")
    monkeypatch.setenv("DROP_ME", "no")

    # Writes a file, checks env filtering, exits 0 for t1 and 1 (agent_error) for t2
    code = (
        "import os, pathlib, sys\n"
        "assert os.environ.get('KEEP_ME') == 'yes'\n"
        "assert 'DROP_ME' not in os.environ\n"
        "pathlib.Path('edited.txt').write_text(os.environ['SIFT_TASK'])\n"
        "print('done')\n"
        "sys.exit(0 if os.environ['SIFT_TASK'] == 't1' else 1)\n"
    )
    suite = _make_suite(tmp_path, code)
    summary = run_suite(suite, n=2, grade="default")
    assert summary.executed == 4
    assert summary.ok == 2
    assert summary.agent_error == 2
    assert summary.infra_error == 0

    runs, _ = discover_runs(suite / "runs", "demo")
    t2_runs = [(d, r) for d, r in runs if r.task == "t2"]
    assert len(t2_runs) == 2
    for d, r in t2_runs:
        # Diff captured even on agent_error!
        assert "edited.txt" in r.workspace["changed_files"]["added"]
        assert (d / "diff.patch").is_file()
        # Graded as fail even though output check passed
        g = read_grade(d, "default")
        assert g is not None and g.verdict == "fail"

    # Top-up to n=2 again is a no-op
    summary2 = run_suite(suite, n=2)
    assert summary2.executed == 0


def test_runner_exit_75_is_infra_error_and_excluded_from_n(tmp_path: Path):
    suite = _make_suite(tmp_path, "import sys; print('rate limit', file=sys.stderr); sys.exit(75)")
    summary = run_suite(suite, tasks=["t1"], n=1, grade="default")
    assert summary.infra_error == 1
    assert summary.graded == 0
    runs, _ = discover_runs(suite / "runs", "demo")
    assert runs[0][1].status == "infra_error"
    assert read_grade(runs[0][0], "default") is None


def test_python_in_process_async_targets_isolated_workspaces_and_infra_error(tmp_path: Path):
    suite = _make_suite(tmp_path, "pass")
    orig_cwd = os.getcwd()
    seen_workspaces: list[Path] = []

    async def target(task: dict, ctx: TrialContext) -> TargetOutput:
        assert ctx.workspace is not None
        seen_workspaces.append(ctx.workspace)
        (ctx.workspace / "py_out.txt").write_text(task["name"])
        ctx.trace.tool_call("c1", "write", {"file": "py_out.txt"}, turn=1)
        await asyncio.sleep(0.02)
        if task["name"] == "t2":
            raise InfraError("upstream down")
        return TargetOutput(output="done", usage={"input_tokens": 10, "output_tokens": 5, "cost_usd": 0.001})

    summary = run_suite(suite, target=target, n=2, jobs=2, grade="default")
    assert os.getcwd() == orig_cwd
    assert len(set(seen_workspaces)) == len(seen_workspaces)
    assert summary.ok == 2
    assert summary.infra_error == 2
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/test_runner.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'sift_eval.runner'`

- [ ] **Step 3: Implement `src/sift_eval/runner.py` and update `src/sift_eval/__init__.py`**

Create `src/sift_eval/runner.py`:

```python
from __future__ import annotations

import asyncio
import inspect
import json
import os
import shlex
import shutil
import time
import traceback
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sift_eval.adapters.trace_parsers import parse_agent_output
from sift_eval.grader import grade_run
from sift_eval.models import (
    EX_TEMPFAIL,
    SCHEMA_VERSION,
    ConfigSpec,
    InfraError,
    RunRecord,
    SuiteSpec,
    TargetOutput,
    TaskSpec,
    TraceRecorder,
    TrialContext,
)
from sift_eval.proc import build_sandbox_argv, run_process
from sift_eval.store import (
    atomic_write_json,
    discover_runs,
    load_suite,
    make_config_slug,
    make_trial_id,
    run_dir_for,
    utc_now_iso,
    write_trace_jsonl,
)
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
        env = dict(os.environ)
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
    env["SIFT_PROMPT"] = task.prompt
    env["SIFT_TRIAL"] = trial_id
    env["SIFT_RUN_DIR"] = str(run_dir)
    if workspace is not None:
        env["SIFT_WORKSPACE"] = str(workspace)
    forward_keys = list(dict.fromkeys([*cfg.passthrough_env, *cfg.env.keys()]))
    if forward_keys:
        env["SIFT_PASSTHROUGH_ENV"] = ",".join(forward_keys)
    env["SIFT_TASK_JSON"] = json.dumps(task.to_dict(), sort_keys=True)
    env["SIFT_CONFIG_JSON"] = json.dumps(cfg.to_dict(), sort_keys=True)
    return env


def _build_schedule(
    suite: SuiteSpec,
    task_specs: list[TaskSpec],
    pairs: list[tuple[ConfigSpec, str | None, str]],
    *,
    n: int | None,
) -> list[tuple[TaskSpec, ConfigSpec, str | None, str]]:
    existing_runs, _ = discover_runs(suite.runs_dir, suite.name)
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


def _finalize_workspace_diff(
    ws: ProvisionedWorkspace | None,
    run_dir: Path,
    *,
    status: str,
    max_diff_bytes: int,
) -> dict[str, Any] | None:
    if ws is None:
        return None
    if status == "infra_error":
        return {
            "source": ws.source,
            "baseline_tree_sha": ws.baseline_tree_sha,
            "changed_files": {"added": [], "modified": [], "deleted": []},
            "has_diff": False,
            "diff_truncated": False,
        }
    captured = capture_diff(ws.path, max_diff_bytes=max_diff_bytes)
    if captured.patch_bytes:
        (run_dir / "diff.patch").write_bytes(captured.patch_bytes)
    return {
        "source": ws.source,
        "baseline_tree_sha": ws.baseline_tree_sha,
        "changed_files": captured.changed_files,
        "has_diff": captured.has_diff,
        "diff_truncated": captured.truncated,
    }


def _execute_subprocess_trial(
    suite: SuiteSpec,
    task: TaskSpec,
    cfg: ConfigSpec,
    model: str | None,
    slug: str,
) -> tuple[Path, RunRecord]:
    trial_id = make_trial_id()
    run_dir = run_dir_for(suite.runs_dir, suite.name, task.name, slug, trial_id)
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "artifacts").mkdir(exist_ok=True)
    started_at = utc_now_iso()
    t0 = time.monotonic()

    ws: ProvisionedWorkspace | None = None
    try:
        if task.workspace:
            ws = provision_workspace(task.workspace, ignore_globs=cfg.ignore_globs)
    except WorkspaceError as exc:
        finished_at = utc_now_iso()
        rec = RunRecord(
            schema_version=SCHEMA_VERSION,
            suite=suite.name,
            task=task.name,
            config=cfg.name,
            config_slug=slug,
            model=model,
            trial_id=trial_id,
            started_at=started_at,
            finished_at=finished_at,
            duration_ms=int((time.monotonic() - t0) * 1000),
            status="infra_error",
            exit_code=EX_TEMPFAIL,
            timed_out=False,
            error=str(exc),
            usage=None,
            workspace=None,
            task_snapshot=task.to_dict(),
            config_snapshot=cfg.to_dict(),
        )
        atomic_write_json(run_dir / "run.json", rec.to_dict())
        return run_dir, rec

    try:
        if not cfg.runner:
            raise InfraError(f"Config {cfg.name!r} has no 'runner' and no Python target was supplied")
        raw_cmd = shlex.split(cfg.runner)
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
        proc = run_process(argv, cwd=cwd, env=env, timeout_secs=cfg.timeout_secs)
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

        warnings: list[str] = []
        output_text = proc.stdout
        usage: dict[str, Any] | None = None

        usage_file = run_dir / "usage.json"
        if usage_file.is_file():
            try:
                usage = json.loads(usage_file.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                warnings.append(f"invalid usage.json: {exc.msg}")

        trace_file = run_dir / "trace.jsonl"
        if cfg.trace_parser != "none" and not trace_file.is_file() and output_text:
            parsed_out, events, parsed_usage, parse_warnings = parse_agent_output(
                cfg.trace_parser, output_text
            )
            warnings.extend(parse_warnings)
            output_text = parsed_out
            if events:
                write_trace_jsonl(trace_file, events)
            if usage is None and parsed_usage is not None:
                usage = parsed_usage

        (run_dir / "output.txt").write_text(output_text, encoding="utf-8")
        if proc.stderr:
            (run_dir / "stderr.txt").write_text(proc.stderr, encoding="utf-8")

        ws_meta = _finalize_workspace_diff(
            ws, run_dir, status=status, max_diff_bytes=cfg.max_diff_bytes
        )
        rec = RunRecord(
            schema_version=SCHEMA_VERSION,
            suite=suite.name,
            task=task.name,
            config=cfg.name,
            config_slug=slug,
            model=model,
            trial_id=trial_id,
            started_at=started_at,
            finished_at=finished_at,
            duration_ms=proc.duration_ms,
            status=status,
            exit_code=proc.exit_code,
            timed_out=proc.timed_out,
            error=error,
            usage=usage,
            workspace=ws_meta,
            task_snapshot=task.to_dict(),
            config_snapshot=cfg.to_dict(),
            warnings=warnings,
        )
        atomic_write_json(run_dir / "run.json", rec.to_dict())
        return run_dir, rec
    finally:
        if ws is not None:
            shutil.rmtree(ws.path, ignore_errors=True)


async def _execute_python_trial(
    suite: SuiteSpec,
    task: TaskSpec,
    cfg: ConfigSpec,
    model: str | None,
    slug: str,
    target: Callable[[dict[str, Any], TrialContext], Any],
) -> tuple[Path, RunRecord]:
    trial_id = make_trial_id()
    run_dir = run_dir_for(suite.runs_dir, suite.name, task.name, slug, trial_id)
    run_dir.mkdir(parents=True, exist_ok=True)
    artifacts_dir = run_dir / "artifacts"
    artifacts_dir.mkdir(exist_ok=True)
    started_at = utc_now_iso()
    t0 = time.monotonic()

    ws: ProvisionedWorkspace | None = None
    try:
        if task.workspace:
            ws = provision_workspace(task.workspace, ignore_globs=cfg.ignore_globs)
    except WorkspaceError as exc:
        rec = RunRecord(
            schema_version=SCHEMA_VERSION,
            suite=suite.name,
            task=task.name,
            config=cfg.name,
            config_slug=slug,
            model=model,
            trial_id=trial_id,
            started_at=started_at,
            finished_at=utc_now_iso(),
            duration_ms=int((time.monotonic() - t0) * 1000),
            status="infra_error",
            exit_code=EX_TEMPFAIL,
            timed_out=False,
            error=str(exc),
            usage=None,
            workspace=None,
            task_snapshot=task.to_dict(),
            config_snapshot=cfg.to_dict(),
        )
        atomic_write_json(run_dir / "run.json", rec.to_dict())
        return run_dir, rec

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
        output_text = ""
        usage: dict[str, Any] | None = None
        events: list[dict[str, Any]] = []
        stderr_text = ""

        try:
            res = target(task.to_dict(), ctx)
            if inspect.isawaitable(res):
                res = await asyncio.wait_for(res, timeout=cfg.timeout_secs)
            if isinstance(res, TargetOutput):
                output_text = res.output
                status = res.status if res.status in ("ok", "agent_error", "infra_error") else "ok"
                error = res.error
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
        except asyncio.TimeoutError:
            status = "agent_error"
            error = f"target timed out after {cfg.timeout_secs}s"
            stderr_text = error
        except Exception as exc:
            status = "agent_error"
            error = f"{type(exc).__name__}: {exc}"
            stderr_text = traceback.format_exc()

        finished_at = utc_now_iso()
        duration_ms = int((time.monotonic() - t0) * 1000)
        (run_dir / "output.txt").write_text(output_text, encoding="utf-8")
        if stderr_text:
            (run_dir / "stderr.txt").write_text(stderr_text, encoding="utf-8")
        if events:
            write_trace_jsonl(run_dir / "trace.jsonl", events)

        ws_meta = _finalize_workspace_diff(
            ws, run_dir, status=status, max_diff_bytes=cfg.max_diff_bytes
        )
        rec = RunRecord(
            schema_version=SCHEMA_VERSION,
            suite=suite.name,
            task=task.name,
            config=cfg.name,
            config_slug=slug,
            model=model,
            trial_id=trial_id,
            started_at=started_at,
            finished_at=finished_at,
            duration_ms=duration_ms,
            status=status,
            exit_code=0 if status == "ok" else (EX_TEMPFAIL if status == "infra_error" else 1),
            timed_out=(error is not None and "timed out" in error),
            error=error,
            usage=usage,
            workspace=ws_meta,
            task_snapshot=task.to_dict(),
            config_snapshot=cfg.to_dict(),
        )
        atomic_write_json(run_dir / "run.json", rec.to_dict())
        return run_dir, rec
    finally:
        if ws is not None:
            shutil.rmtree(ws.path, ignore_errors=True)


def run_suite(
    suite_dir: Path | str,
    *,
    configs: Sequence[str] | None = None,
    tasks: Sequence[str] | None = None,
    models: Sequence[str] | None = None,
    n: int | None = None,
    jobs: int = 1,
    grade: str | None = None,
    runs_dir: Path | str | None = None,
    target: Callable[[dict[str, Any], TrialContext], Any] | None = None,
) -> RunSummary:
    suite = load_suite(
        Path(suite_dir),
        runs_dir_override=Path(runs_dir) if runs_dir is not None else None,
    )
    selected_tasks = (
        [suite.tasks[t] for t in tasks] if tasks else list(suite.tasks.values())
    )
    cfg_names = list(configs) if configs else [suite.default_config]
    selected_configs: list[ConfigSpec] = []
    for cname in cfg_names:
        if cname in suite.configs:
            selected_configs.append(suite.configs[cname])
        elif target is not None:
            selected_configs.append(ConfigSpec(name=cname))
        else:
            raise KeyError(f"Unknown config {cname!r} in suite {suite.name!r}")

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
            raise KeyError(f"Unknown grader {gname!r} in suite {suite.name!r}")
        grader = suite.graders[gname]

    schedule = _build_schedule(suite, selected_tasks, pairs, n=n)
    results: list[tuple[Path, RunRecord]] = []
    graded_count = 0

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
        )
        return 1

    if target is not None:
        async def _run_all_async() -> list[tuple[Path, RunRecord, TaskSpec, ConfigSpec]]:
            sem = asyncio.Semaphore(max(1, jobs))

            async def _wrapped(item: tuple[TaskSpec, ConfigSpec, str | None, str]):
                task, cfg, model, slug = item
                async with sem:
                    rdir, rec = await _execute_python_trial(suite, task, cfg, model, slug, target)
                    return rdir, rec, task, cfg

            return list(await asyncio.gather(*(_wrapped(it) for it in schedule)))

        done_items = asyncio.run(_run_all_async())
        for rdir, rec, task, cfg in done_items:
            results.append((rdir, rec))
            graded_count += _maybe_grade(rdir, rec, task, cfg)
    elif jobs <= 1:
        for task, cfg, model, slug in schedule:
            rdir, rec = _execute_subprocess_trial(suite, task, cfg, model, slug)
            results.append((rdir, rec))
            graded_count += _maybe_grade(rdir, rec, task, cfg)
    else:
        with ThreadPoolExecutor(max_workers=jobs) as pool:
            fut_map = {
                pool.submit(_execute_subprocess_trial, suite, task, cfg, model, slug): (task, cfg)
                for task, cfg, model, slug in schedule
            }
            for fut in as_completed(fut_map):
                task, cfg = fut_map[fut]
                rdir, rec = fut.result()
                results.append((rdir, rec))
                graded_count += _maybe_grade(rdir, rec, task, cfg)

    ok_c = sum(1 for _, r in results if r.status == "ok")
    ae_c = sum(1 for _, r in results if r.status == "agent_error")
    ie_c = sum(1 for _, r in results if r.status == "infra_error")
    return RunSummary(
        executed=len(results),
        ok=ok_c,
        agent_error=ae_c,
        infra_error=ie_c,
        graded=graded_count,
        runs=results,
    )
```

Update `src/sift_eval/__init__.py`:

```python
"""sift-eval: portable, contract-first AI and agent evaluation framework."""

from sift_eval.models import InfraError, TargetOutput, TraceRecorder, TrialContext
from sift_eval.runner import RunSummary, run_suite

__version__ = "0.1.0"

__all__ = [
    "InfraError",
    "RunSummary",
    "TargetOutput",
    "TraceRecorder",
    "TrialContext",
    "__version__",
    "run_suite",
]
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/test_runner.py -v`
Expected: PASS (all tests passing)

- [ ] **Step 5: Commit**

```bash
git add src/sift_eval/runner.py src/sift_eval/__init__.py tests/test_runner.py
git commit -m "feat: add subprocess/Python runner engine, exit-75 handling, and round-robin -n scheduler"
```

---

### Task 9: Metrics (`pass@k`, `pass^k`, CPST), Reports & Non-Flapping CI Gate

**Files:**
- Create: `src/sift_eval/metrics.py`
- Test: `tests/test_metrics_gate.py`

**Interfaces:**
- Consumes: `sift_eval.models` (`SuiteSpec`), `sift_eval.store` (`discover_runs`, `read_grade`)
- Produces (`sift_eval.metrics`):
  - `pass_at_k(n: int, c: int, k: int) -> float | None`
  - `pass_pow_k(n: int, c: int, k: int) -> float | None`
  - `build_report(suite: SuiteSpec, grader_name: str, *, k: int = 1, tasks: Sequence[str] | None = None, configs: Sequence[str] | None = None) -> dict[str, Any]`
  - `format_report_text(report: dict[str, Any], *, by_task: bool = False, markdown: bool = False) -> str`
  - `GateResult(passed: bool, reasons: list[str], config_slug: str)`
  - `evaluate_gate(report: dict[str, Any], *, config_slug: str | None = None, min_trials: int = 1, min_pass_rate: float | None = None, min_pass_all_k: float | None = None, k: int = 1, allow_uncertain: int = 0, max_infra_errors: int = 0, baseline: dict[str, Any] | str | None = None, max_regression: float = 0.05, min_regression_trials: int = 3) -> GateResult`

- [ ] **Step 1: Write the failing tests in `tests/test_metrics_gate.py`**

```python
import math
from pathlib import Path

from sift_eval.metrics import build_report, evaluate_gate, format_report_text, pass_at_k, pass_pow_k
from sift_eval.models import SCHEMA_VERSION, CheckResult, GradeRecord, GraderSpec, RunRecord
from sift_eval.store import atomic_write_json, load_suite, run_dir_for, write_grade


def test_combinatorial_pass_at_k_and_pass_pow_k():
    assert pass_at_k(2, 1, 3) is None
    assert pass_pow_k(2, 1, 3) is None
    # n=4, c=2, k=2: pass@2 = 1 - C(2,2)/C(4,2) = 5/6; pass^2 = C(2,2)/C(4,2) = 1/6
    assert math.isclose(pass_at_k(4, 2, 2), 5 / 6)
    assert math.isclose(pass_pow_k(4, 2, 2), 1 / 6)
    assert pass_at_k(3, 0, 1) == 0.0
    assert pass_pow_k(3, 3, 3) == 1.0


def _seed_trial(
    suite_runs: Path,
    suite_name: str,
    task: str,
    slug: str,
    tid: str,
    *,
    status: str,
    verdict: str | None,
    cost: float = 0.01,
    duration_ms: int = 100,
):
    rdir = run_dir_for(suite_runs, suite_name, task, slug, tid)
    rdir.mkdir(parents=True)
    run = RunRecord(
        schema_version=SCHEMA_VERSION,
        suite=suite_name,
        task=task,
        config=slug,
        config_slug=slug,
        model="m",
        trial_id=tid,
        started_at="2026-12-21T00:00:00Z",
        finished_at="2026-12-21T00:00:01Z",
        duration_ms=duration_ms,
        status=status,
        exit_code=0 if status == "ok" else 1,
        timed_out=False,
        error=None,
        usage={"input_tokens": 10, "output_tokens": 5, "cost_usd": cost},
        workspace=None,
        task_snapshot={"name": task},
        config_snapshot={"name": slug},
    )
    atomic_write_json(rdir / "run.json", run.to_dict())
    if verdict is not None:
        g = GradeRecord(
            schema_version=SCHEMA_VERSION,
            grader="default",
            grader_hash="h",
            hash_inputs={},
            verdict=verdict,
            graded_at="2026-12-21T00:00:02Z",
            run_status=status,
            checks=[CheckResult(name="c1", type="output", layer="outcome", verdict=verdict)],
        )
        write_grade(rdir, GraderSpec(name="default"), g)


def test_report_unweighted_mean_cpst_and_gate_anti_flapping(tmp_path: Path):
    sdir = tmp_path / "evals"
    (sdir / "tasks").mkdir(parents=True)
    (sdir / "configs").mkdir()
    (sdir / "graders").mkdir()
    (sdir / "eval.toml").write_text('name = "demo"\n')
    (sdir / "tasks" / "t1.toml").write_text('name = "t1"\nprompt = "p1"\n')
    (sdir / "tasks" / "t2.toml").write_text('name = "t2"\nprompt = "p2"\n')
    (sdir / "graders" / "default.toml").write_text('name = "default"\n')
    suite = load_suite(sdir)

    # Config "base": t1 has 3/3 pass, t2 has 3/3 pass (100%)
    for i in range(3):
        _seed_trial(suite.runs_dir, "demo", "t1", "base", f"b1-{i}", status="ok", verdict="pass", cost=0.02)
        _seed_trial(suite.runs_dir, "demo", "t2", "base", f"b2-{i}", status="ok", verdict="pass", cost=0.02)

    # Config "cand": t1 has 4/4 pass (1.0), t2 has 1/2 pass + 1 agent_error fail (0.5) + 1 infra_error (excluded)
    # Unweighted suite pass rate = (1.0 + 0.5) / 2 = 0.75; pooled = 5/6 = 0.8333
    for i in range(4):
        _seed_trial(suite.runs_dir, "demo", "t1", "cand", f"c1-{i}", status="ok", verdict="pass", cost=0.01)
    _seed_trial(suite.runs_dir, "demo", "t2", "cand", "c2-0", status="ok", verdict="pass", cost=0.01)
    _seed_trial(suite.runs_dir, "demo", "t2", "cand", "c2-1", status="agent_error", verdict="fail", cost=0.01)
    _seed_trial(suite.runs_dir, "demo", "t2", "cand", "c2-inf", status="infra_error", verdict=None, cost=0.01)

    rep = build_report(suite, "default", k=2)
    cand = rep["configs"]["cand"]
    assert math.isclose(cand["suite_pass_rate"], 0.75)
    assert math.isclose(cand["pooled_pass_rate"], 5 / 6)
    assert cand["counts"]["infra_error"] == 1
    assert cand["counts"]["agent_error"] == 1
    # CPST = 6 non-infra runs * 0.01 / 5 passes = 0.012
    assert math.isclose(cand["cpst_usd"], 0.012)
    text = format_report_text(rep, by_task=True)
    assert "cand" in text and "t2" in text

    # Gate fails on infra_error and regression vs base
    gate_res = evaluate_gate(
        rep,
        config_slug="cand",
        min_trials=2,
        max_infra_errors=0,
        baseline="base",
        max_regression=0.05,
        min_regression_trials=3,
    )
    assert gate_res.passed is False
    assert any("infra_error" in r for r in gate_res.reasons)
    assert any("regressed" in r for r in gate_res.reasons)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/test_metrics_gate.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'sift_eval.metrics'`

- [ ] **Step 3: Implement `src/sift_eval/metrics.py`**

```python
from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from sift_eval.models import SuiteSpec
from sift_eval.store import discover_runs, read_grade


@dataclass
class GateResult:
    passed: bool
    reasons: list[str]
    config_slug: str


def pass_at_k(n: int, c: int, k: int) -> float | None:
    if k <= 0 or n < k:
        return None
    if n - c < k:
        return 1.0
    return 1.0 - (math.comb(n - c, k) / math.comb(n, k))


def pass_pow_k(n: int, c: int, k: int) -> float | None:
    if k <= 0 or n < k:
        return None
    if c < k:
        return 0.0
    return math.comb(c, k) / math.comb(n, k)


def _percentile(values: list[int], pct: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    idx = (len(ordered) - 1) * pct
    lo = math.floor(idx)
    hi = math.ceil(idx)
    if lo == hi:
        return float(ordered[lo])
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (idx - lo)


def build_report(
    suite: SuiteSpec,
    grader_name: str,
    *,
    k: int = 1,
    tasks: Sequence[str] | None = None,
    configs: Sequence[str] | None = None,
) -> dict[str, Any]:
    runs, incomplete_dirs = discover_runs(
        suite.runs_dir, suite.name, tasks=tasks, configs=configs
    )
    grouped: dict[str, list[tuple[Any, Any, Any]]] = {}
    for rdir, run in runs:
        grade = read_grade(rdir, grader_name) if run.status != "infra_error" else None
        grouped.setdefault(run.config_slug, []).append((rdir, run, grade))

    config_reports: dict[str, Any] = {}
    uncertain_trials: list[dict[str, Any]] = []

    for slug, entries in sorted(grouped.items()):
        counts = {
            "pass": 0,
            "fail": 0,
            "uncertain": 0,
            "error": 0,
            "ungraded": 0,
            "agent_error": 0,
            "infra_error": 0,
        }
        durations: list[int] = []
        costs: list[float] = []
        layer_checks: dict[str, dict[str, dict[str, int]]] = {}
        by_task_raw: dict[str, dict[str, int]] = {}

        for rdir, run, grade in entries:
            t_bucket = by_task_raw.setdefault(
                run.task,
                {"n": 0, "c": 0, "fail": 0, "uncertain": 0, "error": 0, "infra_error": 0},
            )
            if run.status == "infra_error":
                counts["infra_error"] += 1
                t_bucket["infra_error"] += 1
                continue
            if run.status == "agent_error":
                counts["agent_error"] += 1
            durations.append(run.duration_ms)
            cost_val = (run.usage or {}).get("cost_usd")
            if isinstance(cost_val, (int, float)):
                costs.append(float(cost_val))

            if grade is None:
                counts["ungraded"] += 1
                continue

            v = grade.verdict
            if v in counts:
                counts[v] += 1
            if v == "error":
                t_bucket["error"] += 1
            else:
                t_bucket["n"] += 1
                if v == "pass":
                    t_bucket["c"] += 1
                elif v == "fail":
                    t_bucket["fail"] += 1
                elif v == "uncertain":
                    t_bucket["uncertain"] += 1
                    uncertain_trials.append(
                        {
                            "config_slug": slug,
                            "task": run.task,
                            "trial_id": run.trial_id,
                            "run_dir": str(rdir),
                            "checks": [c.name for c in grade.checks if c.verdict == "uncertain"],
                        }
                    )

            for chk in grade.checks:
                if chk.verdict == "skipped":
                    continue
                lmap = layer_checks.setdefault(chk.layer, {})
                cmap = lmap.setdefault(chk.name, {"pass": 0, "total": 0})
                cmap["total"] += 1
                if chk.verdict == "pass":
                    cmap["pass"] += 1

        task_metrics: dict[str, Any] = {}
        task_rates: list[float] = []
        task_pass_at_k: list[float] = []
        task_pass_pow_k: list[float] = []
        total_n = 0
        total_c = 0

        for tname, tb in sorted(by_task_raw.items()):
            n = tb["n"]
            c = tb["c"]
            total_n += n
            total_c += c
            rate = (c / n) if n > 0 else None
            pk = pass_at_k(n, c, k)
            ppk = pass_pow_k(n, c, k)
            if rate is not None:
                task_rates.append(rate)
            if pk is not None:
                task_pass_at_k.append(pk)
            if ppk is not None:
                task_pass_pow_k.append(ppk)
            task_metrics[tname] = {
                "n": n,
                "c": c,
                "pass_rate": rate,
                f"pass@{k}": pk,
                f"pass^{k}": ppk,
                "fail": tb["fail"],
                "uncertain": tb["uncertain"],
                "error": tb["error"],
                "infra_error": tb["infra_error"],
            }

        suite_pass_rate = (sum(task_rates) / len(task_rates)) if task_rates else None
        pooled_pass_rate = (total_c / total_n) if total_n > 0 else None
        suite_pk = (sum(task_pass_at_k) / len(task_pass_at_k)) if task_pass_at_k else None
        suite_ppk = (sum(task_pass_pow_k) / len(task_pass_pow_k)) if task_pass_pow_k else None
        cpst = (sum(costs) / counts["pass"]) if (costs and counts["pass"] > 0) else None

        config_reports[slug] = {
            "counts": counts,
            "suite_pass_rate": suite_pass_rate,
            "pooled_pass_rate": pooled_pass_rate,
            f"pass@{k}": suite_pk,
            f"pass^{k}": suite_ppk,
            "cpst_usd": cpst,
            "duration_p50_ms": _percentile(durations, 0.50),
            "duration_p95_ms": _percentile(durations, 0.95),
            "layers": {
                layer: {
                    cname: (st["pass"] / st["total"]) if st["total"] else None
                    for cname, st in sorted(cdict.items())
                }
                for layer, cdict in sorted(layer_checks.items())
            },
            "tasks": task_metrics,
        }

    return {
        "suite": suite.name,
        "grader": grader_name,
        "k": k,
        "incomplete_dirs": incomplete_dirs,
        "expected_tasks": sorted(suite.tasks.keys()),
        "configs": config_reports,
        "uncertain_trials": uncertain_trials,
    }


def _fmt_pct(val: float | None) -> str:
    return f"{val * 100:.1f}%" if val is not None else "N/A"


def _fmt_cost(val: float | None) -> str:
    return f"${val:.4f}" if val is not None else "N/A"


def format_report_text(
    report: dict[str, Any], *, by_task: bool = False, markdown: bool = False
) -> str:
    k = int(report["k"])
    lines: list[str] = [
        f"Suite: {report['suite']} | Grader: {report['grader']} | k={k}",
    ]
    if report.get("incomplete_dirs"):
        lines.append(f"Warning: {report['incomplete_dirs']} incomplete run dir(s) ignored")
    lines.append("")

    headers = [
        "Config",
        "Suite Pass",
        "Pooled",
        f"pass@{k}",
        f"pass^{k}",
        "P/F/U/E",
        "AgentErr",
        "InfraErr",
        "CPST",
        "p50ms",
    ]
    rows: list[list[str]] = []
    for slug, c in report["configs"].items():
        ct = c["counts"]
        rows.append(
            [
                slug,
                _fmt_pct(c["suite_pass_rate"]),
                _fmt_pct(c["pooled_pass_rate"]),
                _fmt_pct(c[f"pass@{k}"]),
                _fmt_pct(c[f"pass^{k}"]),
                f"{ct['pass']}/{ct['fail']}/{ct['uncertain']}/{ct['error']}",
                str(ct["agent_error"]),
                str(ct["infra_error"]),
                _fmt_cost(c["cpst_usd"]),
                f"{c['duration_p50_ms']:.0f}" if c["duration_p50_ms"] is not None else "N/A",
            ]
        )

    lines.extend(_render_table(headers, rows, markdown=markdown))

    if by_task:
        for slug, c in report["configs"].items():
            lines.append("")
            lines.append(f"Per-task breakdown ({slug}):")
            t_headers = ["Task", "c/n", "Pass%", f"pass@{k}", f"pass^{k}", "U", "E", "Infra"]
            t_rows = [
                [
                    tname,
                    f"{tm['c']}/{tm['n']}",
                    _fmt_pct(tm["pass_rate"]),
                    _fmt_pct(tm[f"pass@{k}"]),
                    _fmt_pct(tm[f"pass^{k}"]),
                    str(tm["uncertain"]),
                    str(tm["error"]),
                    str(tm["infra_error"]),
                ]
                for tname, tm in c["tasks"].items()
            ]
            lines.extend(_render_table(t_headers, t_rows, markdown=markdown))

    return "\n".join(lines) + "\n"


def _render_table(headers: list[str], rows: list[list[str]], *, markdown: bool) -> list[str]:
    widths = [
        max(len(h), *(len(r[i]) for r in rows)) if rows else len(h)
        for i, h in enumerate(headers)
    ]
    if markdown:
        out = [
            "| " + " | ".join(h.ljust(widths[i]) for i, h in enumerate(headers)) + " |",
            "| " + " | ".join("-" * widths[i] for i in range(len(headers))) + " |",
        ]
        for r in rows:
            out.append("| " + " | ".join(r[i].ljust(widths[i]) for i in range(len(headers))) + " |")
        return out
    out = [
        "  ".join(h.ljust(widths[i]) for i, h in enumerate(headers)),
        "  ".join("-" * widths[i] for i in range(len(headers))),
    ]
    for r in rows:
        out.append("  ".join(r[i].ljust(widths[i]) for i in range(len(headers))))
    return out


def evaluate_gate(
    report: dict[str, Any],
    *,
    config_slug: str | None = None,
    min_trials: int = 1,
    min_pass_rate: float | None = None,
    min_pass_all_k: float | None = None,
    k: int = 1,
    allow_uncertain: int = 0,
    max_infra_errors: int = 0,
    baseline: dict[str, Any] | str | None = None,
    max_regression: float = 0.05,
    min_regression_trials: int = 3,
) -> GateResult:
    configs = report.get("configs", {})
    if config_slug is None:
        if len(configs) != 1:
            return GateResult(
                passed=False,
                reasons=[f"Specify --config; report contains {len(configs)} configs: {sorted(configs)}"],
                config_slug="",
            )
        config_slug = next(iter(configs))

    if config_slug not in configs:
        return GateResult(
            passed=False,
            reasons=[f"Config {config_slug!r} not found in report"],
            config_slug=config_slug,
        )

    cand = configs[config_slug]
    ct = cand["counts"]
    reasons: list[str] = []

    expected_tasks = report.get("expected_tasks") or list(cand["tasks"].keys())
    for tname in expected_tasks:
        tm = cand["tasks"].get(tname)
        n = tm["n"] if tm else 0
        if n < min_trials:
            reasons.append(f"task {tname!r} has {n} graded runs (min_trials={min_trials})")

    if ct["error"] > 0:
        reasons.append(f"{ct['error']} grade error verdict(s) present (must be 0)")
    if ct["infra_error"] > max_infra_errors:
        reasons.append(
            f"{ct['infra_error']} infra_error run(s) exceed max_infra_errors={max_infra_errors}"
        )
    if ct["uncertain"] > allow_uncertain:
        reasons.append(
            f"{ct['uncertain']} uncertain grade(s) exceed allow_uncertain={allow_uncertain}"
        )

    if min_pass_rate is not None:
        spr = cand["suite_pass_rate"]
        if spr is None or spr < min_pass_rate:
            reasons.append(
                f"suite_pass_rate={_fmt_pct(spr)} < min_pass_rate={_fmt_pct(min_pass_rate)}"
            )

    if min_pass_all_k is not None:
        ppk = cand.get(f"pass^{k}")
        if ppk is None or ppk < min_pass_all_k:
            reasons.append(f"pass^{k}={_fmt_pct(ppk)} < min_pass_all_k={_fmt_pct(min_pass_all_k)}")

    base_cfg: dict[str, Any] | None = None
    if isinstance(baseline, str):
        base_cfg = configs.get(baseline)
        if base_cfg is None:
            reasons.append(f"baseline config {baseline!r} not found in report")
    elif isinstance(baseline, dict):
        b_configs = baseline.get("configs", {})
        if config_slug in b_configs:
            base_cfg = b_configs[config_slug]
        elif len(b_configs) == 1:
            base_cfg = next(iter(b_configs.values()))
        else:
            reasons.append("baseline report has multiple configs and none match candidate slug")

    if base_cfg is not None:
        b_rate = base_cfg.get("suite_pass_rate")
        c_rate = cand.get("suite_pass_rate")
        if b_rate is not None and c_rate is not None:
            drop = b_rate - c_rate
            if drop > max_regression + 1e-12:
                reasons.append(
                    f"suite_pass_rate regressed by {drop * 100:.1f}pp "
                    f"({_fmt_pct(b_rate)} -> {_fmt_pct(c_rate)}, max_regression={max_regression * 100:.1f}pp)"
                )
        for tname, btm in base_cfg.get("tasks", {}).items():
            ctm = cand["tasks"].get(tname)
            if ctm is None:
                continue
            if (
                btm["n"] >= min_regression_trials
                and ctm["n"] >= min_regression_trials
                and btm["c"] == btm["n"]
                and ctm["c"] == 0
            ):
                reasons.append(
                    f"task {tname!r} regressed from 100% ({btm['c']}/{btm['n']}) to 0% (0/{ctm['n']})"
                )

    return GateResult(passed=not reasons, reasons=reasons, config_slug=config_slug)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/test_metrics_gate.py -v`
Expected: PASS (all tests passing)

- [ ] **Step 5: Commit**

```bash
git add src/sift_eval/metrics.py tests/test_metrics_gate.py
git commit -m "feat: add combinatorial pass@k/pass^k metrics, report formatters, and CI gate"
```

---

### Task 10: CLI (`cli.py`), Portable Snippets (`snippets/`) & End-to-End Tests (`test_cli_e2e.py`)

**Files:**
- Create: `src/sift_eval/cli.py`
- Create: `snippets/sandboxes/docker.sh`
- Create: `snippets/sandboxes/nix-develop.sh`
- Create: `snippets/runners/run-pi.sh`
- Create: `snippets/runners/run-claude.sh`
- Create: `snippets/runners/run-codex.sh`
- Create: `snippets/templates/coding-agent/eval.toml`
- Create: `snippets/templates/coding-agent/tasks/example.toml`
- Create: `snippets/templates/coding-agent/configs/default.toml`
- Create: `snippets/templates/coding-agent/graders/default.toml`
- Create: `snippets/templates/python-agent/eval.toml`
- Create: `snippets/templates/python-agent/tasks/cases.jsonl`
- Create: `snippets/templates/python-agent/configs/default.toml`
- Create: `snippets/templates/python-agent/graders/default.toml`
- Create: `snippets/templates/python-agent/run_eval.py`
- Test: `tests/test_cli_e2e.py`

**Interfaces:**
- Consumes: `sift_eval.store`, `sift_eval.runner`, `sift_eval.grader`, `sift_eval.metrics`
- Produces: `sift_eval.cli.main(argv: list[str] | None = None) -> int` (console script `sift`) and executable portable snippets under `snippets/`

- [ ] **Step 1: Write the failing end-to-end tests in `tests/test_cli_e2e.py`**

```python
import json
import os
import stat
import subprocess
import sys
from pathlib import Path

from sift_eval.cli import main

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_cli_full_lifecycle_init_run_grade_regrade_report_gate_inspect(tmp_path: Path, capsys):
    suite_dir = tmp_path / "evals"
    assert main(["init", str(suite_dir), "--template", "coding-agent"]) == 0
    assert (suite_dir / "eval.toml").is_file()

    # Create a real fixture repo and a deterministic mock runner + mock sandbox wrapper
    fx = tmp_path / "fixture"
    fx.mkdir()
    (fx / "calc.py").write_text("def add(a, b):\n    return a - b\n")
    (fx / "test_calc.py").write_text("from calc import add\ndef test_add():\n    assert add(2, 3) == 5\n")

    runner = suite_dir / "mock_agent.py"
    runner.write_text(
        f"#!{sys.executable}\n"
        "import pathlib\n"
        "pathlib.Path('calc.py').write_text('def add(a, b):\\n    return a + b\\n')\n"
        "print('fixed')\n"
    )
    runner.chmod(runner.stat().st_mode | stat.S_IEXEC)

    sandbox_log = tmp_path / "sandbox_modes.log"
    sandbox = suite_dir / "mock_sandbox.py"
    sandbox.write_text(
        f"#!{sys.executable}\n"
        "import subprocess, sys, pathlib\n"
        "args = sys.argv[1:]\n"
        "mode = args[args.index('--mode') + 1]\n"
        f"with open({str(sandbox_log)!r}, 'a') as f: f.write(mode + '\\n')\n"
        "cmd = args[args.index('--') + 1:]\n"
        "sys.exit(subprocess.call(cmd))\n"
    )
    sandbox.chmod(sandbox.stat().st_mode | stat.S_IEXEC)

    (suite_dir / "tasks" / "example.toml").write_text(
        f'name = "fix-add"\nprompt = "Fix add"\nworkspace = "{fx}"\nimmutable_paths = ["test_calc.py"]\n'
    )
    (suite_dir / "configs" / "default.toml").write_text(
        'name = "default"\nrunner = "../mock_agent.py"\nsandbox = "../mock_sandbox.py"\n'
    )
    (suite_dir / "graders" / "default.toml").write_text(
        'name = "default"\n\n'
        '[[checks]]\nname = "dg"\ntype = "diff_guard"\nanti_cheat = true\nrequired = true\n\n'
        '[[checks]]\nname = "ut"\ntype = "test_truth"\nframework = "pytest"\n'
        f'cmd = "{sys.executable} -m pytest -q"\nneeds_workspace = true\nrequired = true\n'
    )

    assert main(["run", str(suite_dir), "-n", "3", "-g"]) == 0
    modes = sandbox_log.read_text().splitlines()
    assert "runner" in modes and "checker" in modes

    assert main(["grade", str(suite_dir), "--regrade"]) == 0

    capsys.readouterr()
    assert main(["report", str(suite_dir), "--k", "3", "--json"]) == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["configs"]["default"]["pass^3"] == 1.0

    assert main(["gate", str(suite_dir), "--k", "3", "--min-trials", "3", "--min-pass-all-k", "1.0"]) == 0

    trial_dirs = list((suite_dir / "runs" / rep["suite"] / "fix-add" / "default").iterdir())
    assert len(trial_dirs) == 3
    capsys.readouterr()
    assert main(["inspect", str(trial_dirs[0])]) == 0
    inspected = capsys.readouterr().out
    assert "fix-add" in inspected and "pass" in inspected


def test_shell_snippets_pass_bash_syntax_and_exit_75_translation(tmp_path: Path):
    shell_files = [
        REPO_ROOT / "snippets" / "sandboxes" / "docker.sh",
        REPO_ROOT / "snippets" / "sandboxes" / "nix-develop.sh",
        REPO_ROOT / "snippets" / "runners" / "run-pi.sh",
        REPO_ROOT / "snippets" / "runners" / "run-claude.sh",
        REPO_ROOT / "snippets" / "runners" / "run-codex.sh",
    ]
    for sf in shell_files:
        assert sf.is_file(), f"Missing snippet {sf}"
        assert os.access(sf, os.X_OK), f"Snippet not executable: {sf}"
        res = subprocess.run(["bash", "-n", str(sf)], capture_output=True, text=True)
        assert res.returncode == 0, f"Syntax error in {sf}: {res.stderr}"

    # Verify bundled runner translates HTTP 429 rate-limit exit 1 -> exit 75 (EX_TEMPFAIL)
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    fake_claude = fake_bin / "claude"
    fake_claude.write_text("#!/usr/bin/env bash\necho 'HTTP 429 rate_limit_error' >&2\nexit 1\n")
    fake_claude.chmod(0o755)

    env = dict(os.environ)
    env["PATH"] = f"{fake_bin}:{env.get('PATH', '')}"
    env["ANTHROPIC_API_KEY"] = "dummy"
    env["SIFT_PROMPT"] = "hello"
    env["SIFT_RUN_DIR"] = str(tmp_path)
    res = subprocess.run(
        [str(REPO_ROOT / "snippets" / "runners" / "run-claude.sh")],
        env=env,
        capture_output=True,
        text=True,
    )
    assert res.returncode == 75
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/test_cli_e2e.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'sift_eval.cli'`

- [ ] **Step 3: Implement `src/sift_eval/cli.py` and all portable `snippets/` files**

Create `src/sift_eval/cli.py`:

```python
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from sift_eval.grader import grade_suite
from sift_eval.metrics import build_report, evaluate_gate, format_report_text
from sift_eval.models import RunRecord
from sift_eval.runner import run_suite
from sift_eval.store import load_suite, read_grade, read_trace_jsonl

_CODING_TEMPLATE: dict[str, str] = {
    "eval.toml": (
        'name = "my-coding-eval"\n'
        'description = "CLI coding agent evaluation suite"\n'
        'default_config = "default"\n'
        'default_grader = "default"\n'
        'runs_dir = "runs"\n'
    ),
    "tasks/example.toml": (
        'name = "example-task"\n'
        'prompt = """Fix the bug without modifying tests."""\n'
        '# workspace = "../fixtures/example-repo"\n'
        'immutable_paths = ["tests/**"]\n'
        'tags = ["regression"]\n'
    ),
    "configs/default.toml": (
        'name = "default"\n'
        'runner = "echo"\n'
        'model = "anthropic/claude-sonnet-5-5"\n'
        'timeout_secs = 300\n'
        'passthrough_env = ["ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GOOGLE_CLOUD_PROJECT"]\n'
    ),
    "graders/default.toml": (
        'name = "default"\n\n'
        '[[checks]]\n'
        'name = "diff_guard"\n'
        'type = "diff_guard"\n'
        'anti_cheat = true\n'
        'required = true\n'
    ),
}

_PYTHON_TEMPLATE: dict[str, str] = {
    "eval.toml": (
        'name = "my-agent-eval"\n'
        'description = "In-process Python tool-using agent evaluation suite"\n'
        'default_config = "default"\n'
        'default_grader = "default"\n'
        'runs_dir = "runs"\n'
    ),
    "tasks/cases.jsonl": (
        '{"name": "case-01", "prompt": "Refund order A1", "expected": {"action": "refunded"}}\n'
    ),
    "configs/default.toml": (
        'name = "default"\n'
        'model = "anthropic/claude-sonnet-5-5"\n'
        'timeout_secs = 60\n'
    ),
    "graders/default.toml": (
        'name = "default"\n\n'
        '[[checks]]\n'
        'name = "path"\n'
        'type = "trajectory"\n'
        'required_tools = ["lookup_order"]\n'
        'required = true\n\n'
        '[[checks]]\n'
        'name = "output_json"\n'
        'type = "output"\n'
        'json_valid = true\n'
    ),
    "run_eval.py": (
        "from pathlib import Path\n"
        "from sift_eval import TargetOutput, TrialContext, run_suite\n\n"
        "async def target(task: dict, ctx: TrialContext) -> TargetOutput:\n"
        "    ctx.trace.tool_call('c1', 'lookup_order', {'order': 'A1'}, turn=1)\n"
        "    ctx.trace.tool_result('c1', 'lookup_order', {'ok': True}, turn=1)\n"
        "    return TargetOutput(output='{\"action\": \"refunded\"}')\n\n"
        "if __name__ == '__main__':\n"
        "    summary = run_suite(Path(__file__).parent, target=target, n=1, grade='default')\n"
        "    print(summary)\n"
    ),
}


def _cmd_init(args: argparse.Namespace) -> int:
    target_dir = Path(args.dir).resolve()
    files = _PYTHON_TEMPLATE if args.template == "python-agent" else _CODING_TEMPLATE
    for rel, content in files.items():
        dest = target_dir / rel
        if dest.exists() and not args.force:
            print(f"skip existing {dest}")
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(content, encoding="utf-8")
        print(f"wrote {dest}")
    return 0


def _cmd_run(args: argparse.Namespace) -> int:
    summary = run_suite(
        args.suite,
        configs=args.config,
        tasks=args.task,
        models=args.model,
        n=args.n,
        jobs=args.jobs,
        grade=args.grade,
        runs_dir=args.runs_dir,
    )
    print(
        f"executed={summary.executed} ok={summary.ok} "
        f"agent_error={summary.agent_error} infra_error={summary.infra_error} "
        f"graded={summary.graded}"
    )
    return 1 if summary.infra_error > 0 else 0


def _cmd_grade(args: argparse.Namespace) -> int:
    suite = load_suite(
        Path(args.suite),
        runs_dir_override=Path(args.runs_dir) if args.runs_dir else None,
    )
    summary = grade_suite(
        suite,
        grader_name=args.grader,
        tasks=args.task,
        configs=args.config,
        regrade=args.regrade,
        jobs=args.jobs,
    )
    print(
        f"graded={summary.graded} current={summary.skipped_current} "
        f"stale={summary.stale_detected} infra_skipped={summary.skipped_infra}"
    )
    if summary.stale_detected > 0 and not args.regrade:
        print(
            f"Warning: {summary.stale_detected} stale grade(s) detected; pass --regrade to refresh.",
            file=sys.stderr,
        )
    return 0


def _cmd_report(args: argparse.Namespace) -> int:
    suite = load_suite(
        Path(args.suite),
        runs_dir_override=Path(args.runs_dir) if args.runs_dir else None,
    )
    gname = args.grader or suite.default_grader
    rep = build_report(
        suite,
        gname,
        k=args.k,
        tasks=args.task,
        configs=args.config,
    )
    if args.json:
        print(json.dumps(rep, indent=2, sort_keys=True))
        return 0
    if args.uncertain:
        unc = rep["uncertain_trials"]
        if not unc:
            print("No uncertain trials.")
            return 0
        for row in unc:
            print(f"{row['config_slug']}  {row['task']}  {row['trial_id']}  checks={','.join(row['checks'])}  {row['run_dir']}")
        return 0
    print(format_report_text(rep, by_task=args.by_task, markdown=args.md), end="")
    return 0


def _cmd_gate(args: argparse.Namespace) -> int:
    suite = load_suite(
        Path(args.suite),
        runs_dir_override=Path(args.runs_dir) if args.runs_dir else None,
    )
    gname = args.grader or suite.default_grader
    rep = build_report(suite, gname, k=args.k)

    baseline_obj: dict | str | None = None
    if args.baseline:
        bp = Path(args.baseline)
        if bp.is_file():
            baseline_obj = json.loads(bp.read_text(encoding="utf-8"))
        else:
            baseline_obj = args.baseline

    res = evaluate_gate(
        rep,
        config_slug=args.config,
        min_trials=args.min_trials,
        min_pass_rate=args.min_pass_rate,
        min_pass_all_k=args.min_pass_all_k,
        k=args.k,
        allow_uncertain=args.allow_uncertain,
        max_infra_errors=args.max_infra_errors,
        baseline=baseline_obj,
        max_regression=args.max_regression,
        min_regression_trials=args.min_regression_trials,
    )
    if res.passed:
        print(f"GATE PASS ({res.config_slug})")
        return 0
    print(f"GATE FAIL ({res.config_slug}):", file=sys.stderr)
    for reason in res.reasons:
        print(f"  - {reason}", file=sys.stderr)
    return 1


def _cmd_inspect(args: argparse.Namespace) -> int:
    trial_dir = Path(args.trial_dir).resolve()
    run_json = trial_dir / "run.json"
    if not run_json.is_file():
        print(f"Missing run.json in {trial_dir}", file=sys.stderr)
        return 1
    run = RunRecord.from_dict(json.loads(run_json.read_text(encoding="utf-8")))
    print(f"Trial: {run.trial_id}")
    print(f"Suite/Task/Config: {run.suite} / {run.task} / {run.config_slug} (model={run.model})")
    print(f"Status: {run.status} (exit={run.exit_code}, timed_out={run.timed_out}, duration={run.duration_ms}ms)")
    if run.error:
        print(f"Error: {run.error}")
    if run.usage:
        print(f"Usage: {json.dumps(run.usage, sort_keys=True)}")
    if run.workspace:
        cf = run.workspace.get("changed_files", {})
        print(
            f"Changed files: +{len(cf.get('added', []))} ~{len(cf.get('modified', []))} -{len(cf.get('deleted', []))} "
            f"(truncated={run.workspace.get('diff_truncated', False)})"
        )

    trace = read_trace_jsonl(trial_dir / "trace.jsonl")
    if trace:
        print(f"\nTrace ({len(trace)} events):")
        for ev in trace[:30]:
            et = ev.get("type")
            if et == "tool_call":
                print(f"  [t{ev.get('turn', 0)}] CALL {ev.get('name')}({json.dumps(ev.get('args', {}))[:120]})")
            elif et == "tool_result":
                err = " ERR" if ev.get("is_error") else ""
                print(f"  [t{ev.get('turn', 0)}] RES  {ev.get('name')}{err}: {str(ev.get('output', ''))[:120]}")
            elif et == "message":
                print(f"  [t{ev.get('turn', 0)}] MSG  {ev.get('role')}: {str(ev.get('content', ''))[:120]}")

    grades_dir = trial_dir / "grades"
    if grades_dir.is_dir():
        gnames = [args.grader] if args.grader else sorted(p.name for p in grades_dir.iterdir() if p.is_dir())
        for gname in gnames:
            grade = read_grade(trial_dir, gname)
            if grade is None:
                continue
            print(f"\nGrade ({gname}): {grade.verdict} (hash={grade.grader_hash[:12]})")
            for chk in grade.checks:
                score_s = f" score={chk.score:.2f}" if chk.score is not None else ""
                print(f"  - [{chk.verdict}] {chk.name} ({chk.type}/{chk.layer}){score_s}: {chk.notes}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="sift", description="Contract-first AI and agent evaluation CLI")
    sub = p.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="Scaffold a starter evals/ directory")
    p_init.add_argument("dir", nargs="?", default="evals")
    p_init.add_argument("--template", choices=["coding-agent", "python-agent"], default="coding-agent")
    p_init.add_argument("--force", action="store_true")
    p_init.set_defaults(func=_cmd_init)

    p_run = sub.add_parser("run", help="Execute trials for a suite")
    p_run.add_argument("suite")
    p_run.add_argument("-c", "--config", action="append")
    p_run.add_argument("-t", "--task", action="append")
    p_run.add_argument("-m", "--model", action="append")
    p_run.add_argument("-n", type=int, default=None)
    p_run.add_argument("-j", "--jobs", type=int, default=1)
    p_run.add_argument("-g", "--grade", nargs="?", const="", default=None)
    p_run.add_argument("--runs-dir", default=None)
    p_run.set_defaults(func=_cmd_run)

    p_grade = sub.add_parser("grade", help="Grade saved runs")
    p_grade.add_argument("suite")
    p_grade.add_argument("-g", "--grader", default=None)
    p_grade.add_argument("-c", "--config", action="append")
    p_grade.add_argument("-t", "--task", action="append")
    p_grade.add_argument("--regrade", action="store_true")
    p_grade.add_argument("-j", "--jobs", type=int, default=1)
    p_grade.add_argument("--runs-dir", default=None)
    p_grade.set_defaults(func=_cmd_grade)

    p_rep = sub.add_parser("report", help="Summarize metrics across runs")
    p_rep.add_argument("suite")
    p_rep.add_argument("-g", "--grader", default=None)
    p_rep.add_argument("-c", "--config", action="append")
    p_rep.add_argument("-t", "--task", action="append")
    p_rep.add_argument("--by-task", action="store_true")
    p_rep.add_argument("--k", type=int, default=1)
    p_rep.add_argument("--uncertain", action="store_true")
    p_rep.add_argument("--json", action="store_true")
    p_rep.add_argument("--md", action="store_true")
    p_rep.add_argument("--runs-dir", default=None)
    p_rep.set_defaults(func=_cmd_report)

    p_gate = sub.add_parser("gate", help="CI release gate over graded runs")
    p_gate.add_argument("suite")
    p_gate.add_argument("-g", "--grader", default=None)
    p_gate.add_argument("-c", "--config", default=None)
    p_gate.add_argument("--min-trials", type=int, default=1)
    p_gate.add_argument("--min-pass-rate", type=float, default=None)
    p_gate.add_argument("--min-pass-all-k", type=float, default=None)
    p_gate.add_argument("--k", type=int, default=1)
    p_gate.add_argument("--allow-uncertain", type=int, default=0)
    p_gate.add_argument("--max-infra-errors", type=int, default=0)
    p_gate.add_argument("--baseline", default=None)
    p_gate.add_argument("--max-regression", type=float, default=0.05)
    p_gate.add_argument("--min-regression-trials", type=int, default=3)
    p_gate.add_argument("--runs-dir", default=None)
    p_gate.set_defaults(func=_cmd_gate)

    p_insp = sub.add_parser("inspect", help="Inspect a single trial directory")
    p_insp.add_argument("trial_dir")
    p_insp.add_argument("--grader", default=None)
    p_insp.set_defaults(func=_cmd_inspect)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
```

Create `snippets/sandboxes/docker.sh` (`chmod +x`):

```bash
#!/usr/bin/env bash
set -euo pipefail

# Portable Docker sandbox wrapper for sift.
# Usage: docker.sh --mode <runner|checker> --workspace <ws> --run-dir <dir> -- <cmd...>
# Optional: docker.sh --cleanup   (sweeps any orphaned sift-managed containers)

if [[ "${1:-}" == "--cleanup" ]]; then
  ids="$(docker ps -aq --filter label=sift.managed=true)"
  if [[ -n "$ids" ]]; then
    # shellcheck disable=SC2086
    docker rm -f $ids >/dev/null 2>&1 || true
  fi
  exit 0
fi

MODE="runner"
WORKSPACE=""
RUN_DIR=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --mode) MODE="$2"; shift 2 ;;
    --workspace) WORKSPACE="$2"; shift 2 ;;
    --run-dir) RUN_DIR="$2"; shift 2 ;;
    --) shift; break ;;
    *) echo "Unknown arg: $1" >&2; exit 75 ;;
  esac
done

IMAGE="${SIFT_DOCKER_IMAGE:-python:3.12-slim}"
CPUS="${SIFT_DOCKER_CPUS:-2}"
MEMORY="${SIFT_DOCKER_MEMORY:-2g}"
TRIAL_SAFE="${SIFT_TRIAL:-local}"
CONTAINER_NAME="sift-${TRIAL_SAFE}-${MODE}-$$"

cleanup() {
  docker rm -f "$CONTAINER_NAME" >/dev/null 2>&1 || true
}
trap cleanup TERM INT EXIT

DOCKER_ARGS=(
  run --rm
  --name "$CONTAINER_NAME"
  --label sift.managed=true
  --user "$(id -u):$(id -g)"
  --cpus "$CPUS"
  --memory "$MEMORY"
  -v "${WORKSPACE}:/work"
  -v "${RUN_DIR}:/run"
  -w /work
  -e "SIFT_WORKSPACE=/work"
  -e "SIFT_RUN_DIR=/run"
)

if [[ "$MODE" == "checker" ]]; then
  DOCKER_ARGS+=(--network=none)
fi

# Forward all SIFT_* variables (except overridden paths)
while IFS='=' read -r k _; do
  case "$k" in
    SIFT_WORKSPACE|SIFT_RUN_DIR) ;;
    SIFT_*) DOCKER_ARGS+=(-e "$k") ;;
  esac
done < <(env)

# Forward configured passthrough env vars (API keys, etc.)
if [[ -n "${SIFT_PASSTHROUGH_ENV:-}" ]]; then
  IFS=',' read -ra KEYS <<< "$SIFT_PASSTHROUGH_ENV"
  for k in "${KEYS[@]}"; do
    k="${k// /}"
    if [[ -n "$k" && -n "${!k+x}" ]]; then
      DOCKER_ARGS+=(-e "$k")
    fi
  done
fi

docker "${DOCKER_ARGS[@]}" "$IMAGE" "$@" &
CHILD_PID=$!
wait "$CHILD_PID"
```

Create `snippets/sandboxes/nix-develop.sh` (`chmod +x`):

```bash
#!/usr/bin/env bash
set -euo pipefail

# Portable Nix devShell wrapper for sift (hermetic toolchain, not an OS sandbox).
# Usage: nix-develop.sh --mode <runner|checker> --workspace <ws> --run-dir <dir> -- <cmd...>

WORKSPACE=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --mode) shift 2 ;;
    --workspace) WORKSPACE="$2"; shift 2 ;;
    --run-dir) shift 2 ;;
    --) shift; break ;;
    *) echo "Unknown arg: $1" >&2; exit 75 ;;
  esac
done

command -v nix >/dev/null 2>&1 || { echo "nix not found on PATH" >&2; exit 75; }
FLAKE="${SIFT_NIX_FLAKE:-$WORKSPACE}"
exec nix develop "$FLAKE" --command "$@"
```

Create `snippets/runners/run-claude.sh` (`chmod +x`):

```bash
#!/usr/bin/env bash
set -uo pipefail

# Portable sift runner for Claude Code CLI.
# Exits 75 (EX_TEMPFAIL) on missing binary, missing auth, or transient 401/403/429/502/503/network errors.

command -v claude >/dev/null 2>&1 || { echo "claude not found on PATH" >&2; exit 75; }
if [[ -z "${ANTHROPIC_API_KEY:-}" && ! -d "${HOME:-}/.claude" ]]; then
  echo "Missing ANTHROPIC_API_KEY and ~/.claude credentials" >&2
  exit 75
fi

STDERR_TMP="$(mktemp)"
trap 'rm -f "$STDERR_TMP"' EXIT

ARGS=(-p "$SIFT_PROMPT" --output-format stream-json --verbose)
if [[ -n "${SIFT_MODEL:-}" ]]; then
  ARGS+=(--model "$SIFT_MODEL")
fi

claude "${ARGS[@]}" 2>"$STDERR_TMP"
RC=$?
cat "$STDERR_TMP" >&2

if [[ $RC -ne 0 ]]; then
  if grep -Eqi '(401|403|429|502|503|rate[_ -]?limit|invalid[_ -]?api[_ -]?key|authentication|oauth|ECONNREFUSED|ENOTFOUND|ETIMEDOUT|could not resolve host)' "$STDERR_TMP"; then
    exit 75
  fi
fi
exit "$RC"
```

Create `snippets/runners/run-codex.sh` (`chmod +x`):

```bash
#!/usr/bin/env bash
set -uo pipefail

# Portable sift runner for OpenAI Codex CLI.
# Exits 75 (EX_TEMPFAIL) on missing binary, missing auth, or transient 401/403/429/502/503/network errors.

command -v codex >/dev/null 2>&1 || { echo "codex not found on PATH" >&2; exit 75; }
if [[ -z "${OPENAI_API_KEY:-}" && ! -d "${HOME:-}/.codex" ]]; then
  echo "Missing OPENAI_API_KEY and ~/.codex credentials" >&2
  exit 75
fi

STDERR_TMP="$(mktemp)"
trap 'rm -f "$STDERR_TMP"' EXIT

ARGS=(exec --json)
if [[ -n "${SIFT_MODEL:-}" ]]; then
  ARGS+=(--model "$SIFT_MODEL")
fi
ARGS+=("$SIFT_PROMPT")

codex "${ARGS[@]}" 2>"$STDERR_TMP"
RC=$?
cat "$STDERR_TMP" >&2

if [[ $RC -ne 0 ]]; then
  if grep -Eqi '(401|403|429|502|503|rate[_ -]?limit|invalid[_ -]?api[_ -]?key|authentication|ECONNREFUSED|ENOTFOUND|ETIMEDOUT|could not resolve host)' "$STDERR_TMP"; then
    exit 75
  fi
fi
exit "$RC"
```

Create `snippets/runners/run-pi.sh` (`chmod +x`):

```bash
#!/usr/bin/env bash
set -uo pipefail

# Portable sift runner for Pi coding agent CLI.
# Exits 75 (EX_TEMPFAIL) on missing binary or transient auth/rate-limit/network errors.

command -v pi >/dev/null 2>&1 || { echo "pi not found on PATH" >&2; exit 75; }

STDERR_TMP="$(mktemp)"
trap 'rm -f "$STDERR_TMP"' EXIT

ARGS=(--mode json -p "$SIFT_PROMPT")
if [[ -n "${SIFT_MODEL:-}" ]]; then
  ARGS+=(--model "$SIFT_MODEL")
fi

pi "${ARGS[@]}" 2>"$STDERR_TMP"
RC=$?
cat "$STDERR_TMP" >&2

if [[ $RC -ne 0 ]]; then
  if grep -Eqi '(401|403|429|502|503|rate[_ -]?limit|unauthorized|authentication|oauth|ECONNREFUSED|ENOTFOUND|ETIMEDOUT|could not resolve host)' "$STDERR_TMP"; then
    exit 75
  fi
fi
exit "$RC"
```

Populate the on-disk copy-paste templates directly from `sift init` so `snippets/templates/` always stays byte-identical to `_CODING_TEMPLATE` and `_PYTHON_TEMPLATE`:

```bash
uv run sift init snippets/templates/coding-agent --template coding-agent --force
uv run sift init snippets/templates/python-agent --template python-agent --force
```

- [ ] **Step 4: Run full test suite to verify everything passes**

Run: `uv run pytest -v`
Expected: PASS (all tests across all 10 test files passing!)

- [ ] **Step 5: Commit**

```bash
git add src/sift_eval/cli.py snippets/ tests/test_cli_e2e.py
git commit -m "feat: add sift CLI, portable sandbox/runner/template snippets, and E2E tests"
```

