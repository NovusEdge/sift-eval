# `sift`: Portable, Contract-First AI & Agent Evaluation Framework

**Date:** 2026-12-21
**Status:** Design Spec (Final, Revision 4)
**Distribution / Module / CLI:** `sift-eval` (PyPI distribution, avoids collision with Sift Science's `Sift`), `sift_eval` (Python import), `sift` (CLI command)

## 1. Overview & Goals

`sift` is a lightweight, language-agnostic evaluation frame backed by a zero-dependency Python 3.11+ CLI and a library of portable snippets. It carries cleanly across repositories and evaluates two primary workloads through **one unified on-disk contract**:

1. **CLI coding agents** (`pi`, `claude`, `codex`, custom shell/Docker/Nix runners) operating in isolated workspaces with real filesystem, git, and test side effects.
2. **Custom tool-using agents in code** (such as Pydantic AI agent loops or arbitrary Python tool loops) running in-process with mocks or fault injection.

### Why Build `sift` Instead of Adopting an Existing Framework?

Rejected alternatives evaluated before designing `sift`:

- **Inspect AI:** strong benchmark harness with Docker sandboxing and error bars, but built around its own Python solver loop and heavyweight task authoring; awkward for driving external CLI coding agents alongside lightweight repo-local checks.
- **Promptfoo / DeepEval / Pydantic Evals:** coupled execution and inline grading (iterating on a checker re-runs and re-bills the model), and oriented around prompt-to-response or in-process function calls rather than workspace diffs and post-run test truth.
- **`smevals`:** closest in spirit (immutable disk runs, executable runners/checkers), but lacks built-in workspace snapshot and baseline-verified diff capture, in-process Python agent adapters, combinatorial `pass@k`/`pass^k`, and a native 4-state verdict model (`pass`/`fail`/`uncertain`/`error`) for calibrated decision models.

`sift` keeps the handrolled core compact (~1,500-2,500 LOC of stdlib-only Python across ~15 small, focused modules) and borrows everything heavy: `ael check`, `open-rattle`, linters, and test runners run as external commands; Docker and Nix sit behind thin wrapper scripts; and decision models run via a single JSON HTTP call.

### Core Design Principles

- **Decoupled execution and grading:** Trials write immutable run directories on disk (`run.json`, `output.txt`, `trace.jsonl`, `diff.patch`). Graders run separately (`sift grade` / `--regrade`) so new checks iterate at $0 agent inference cost.
- **Deterministic and contract-first verification:** Push grading out of prose judges into hard checks: test-runner output truth parsing (catching hidden skips/todos), git-diff anti-cheat and immutable-path guards (inspired by Rattle / `open-rattle`), external AST/contract verifiers (such as `ael check`), and pure-code trajectory invariants.
- **System-1 Decision Models over prose LLM judges:** Replace free-text LLM-as-a-judge prompts with atomic typed questions (`noul`/boolean, `choice`, `score`) via Google Vertex AI Decisions (`gemini-decision-2` using `gcloud`), local Ollama (`pplx-decider` / `pplx-decider-flash`), or any System-One-compatible HTTP endpoint, returning calibrated probabilities and explicit uncertainty bands (`pass`, `fail`, `uncertain`, `error`).
- **Accurate outcome classification:** Agent timeouts and non-zero exits are classified as `agent_error` (never dropped from pass rates), while reserved harness failures (`exit 75` / `EX_TEMPFAIL` or `InfraError`) are isolated as `infra_error`.
- **CLI first, live local web UI later:** Immutable, atomically written JSON/JSONL records on disk serve as the sole source of truth so a future `sift serve` UI can read existing runs with zero schema changes.

### Explicit Non-Goals (v1)

- No SaaS backend, telemetry database, or hosted dashboard.
- No built-in container/VM orchestrator SDKs (Docker and Nix live as small wrapper scripts; Incus is deferred post-v1).
- No generic "helpfulness/coherence" metric catalog.
- No JSON authoring format (TOML for authoring configs, plus JSONL for bulk task datasets; JSON/JSONL only for machine-written run/grade outputs).
- No `weighted_threshold` grader mode, no `git_worktree` mode, no built-in decision-model escalation command (an `exec` checker covers custom escalation if needed), and no live web UI (`sift serve`) in v1.

---

## 2. Authoring Layout & On-Disk Contract

### 2.1 Suite Layout in Any Repository

Authoring files use **TOML** (parsed via Python 3.11+ stdlib `tomllib`), plus **JSONL** (`tasks/*.jsonl`) for bulk dataset rows.

```text
evals/
├── eval.toml               # suite metadata and defaults
├── tasks/                  # *.toml task files, or *.jsonl bulk task lists
│   └── fix-auth-bug.toml
├── configs/                # *.toml runner/model configurations
│   └── pi-sonnet.toml
├── graders/                # *.toml ordered check pipelines
│   └── default.toml
├── runners/                # optional repo-local executable runners (any language)
├── checkers/               # optional repo-local executable checkers (any language)
└── runs/                   # gitignored immutable run/grade records (or external --runs-dir)
```

Relative paths inside `eval.toml`, tasks, configs, and graders resolve relative to the file declaring them (unless absolute or a bare executable name on `PATH`).

#### `eval.toml`

```toml
name = "auth-service"
description = "Regression and capability evals for auth fixes and tool-using agents"
default_config = "default"
default_grader = "default"
runs_dir = "runs"           # relative to eval.toml; overridable via --runs-dir
```

#### Task Schema (`tasks/*.toml` or JSON objects in `tasks/*.jsonl`)

```toml
name = "fix-auth-bug"                       # required; unique within suite ([A-Za-z0-9._-]+)
prompt = """Fix token expiry validation in src/auth.py without modifying tests."""
workspace = "../fixtures/auth-repo"         # optional: dir path, or "<git_repo>@<ref>"
immutable_paths = ["tests/**", ".ael/**"]   # optional: glob patterns enforced by diff_guard
overlay = "../verifiers/fix-auth-bug"       # optional: files overlaid AFTER agent exits, BEFORE checks
tags = ["regression", "auth"]               # optional: filtering and reporting metadata

[expected]                                  # optional: arbitrary task-specific reference data
# e.g. action = "refunded"
```

When `workspace` is set, the trial always uses `clean_git` isolation (Section 3.1). When omitted, no workspace is provisioned.

#### Config Schema (`configs/*.toml`)

```toml
name = "pi-sonnet"
runner = "../runners/run-pi.py"             # executable path (omitted when invoked via Python API)
model = "anthropic/claude-sonnet-5-5"       # optional default model (overridable with -m)
sandbox = "../sandboxes/docker.py"          # optional wrapper executable
trace_parser = "pi"                         # "none" (default) | "pi" | "claude" | "codex"
timeout_secs = 300                          # per-trial runner timeout
max_diff_bytes = 10485760                   # 10 MiB cap for diff.patch
inherit_env = true                          # host runner inherits parent env (false restricts to passthrough_env)
passthrough_env = ["ANTHROPIC_API_KEY", "OPENAI_API_KEY", "OPENROUTER_API_KEY", "GOOGLE_CLOUD_PROJECT"]
ignore_globs = [".git", "__pycache__", ".venv", "node_modules", ".pytest_cache"]

[env]                                       # optional extra static env vars passed to runner
# FOO = "bar"
```

### 2.2 Immutable Run & Grade Layout on Disk

All machine-written files are plain **JSON / JSONL** so any language (`jq`, Python, Node, Go, or a future `sift serve` UI) can read them with zero dependencies:

```text
runs/<suite>/<task>/<config_slug>/<trial_id>/
├── run.json                # written LAST via temp-file + os.replace (atomic commit marker)
├── output.txt              # final assistant/runner text output
├── stderr.txt              # written only when non-empty
├── trace.jsonl             # optional normalized 4-event trace stream
├── diff.patch              # optional git diff produced in the trial workspace
├── artifacts/              # optional extra files written by the runner
└── grades/
    └── <grader>/
        ├── grade.json      # written LAST via temp-file + os.replace
        ├── grader.json     # exact resolved grader spec snapshot
        └── artifacts/      # optional checker outputs (raw test logs, decision-model JSON)
```

**Naming and atomicity rules:**

- `<config_slug>` is `<config>` when using the config's default model, or `<config>@<slugified-model>` when overridden via `-m MODEL`, preventing collisions across model sweeps.
- `<trial_id>` is `YYYYMMDDTHHMMSSZ-<6-char-hex>` (timestamp-sortable and safe under concurrency).
- `run.json` and `grade.json` are written **last** via same-directory temp file + `os.replace`. Incomplete directories lacking `run.json` are ignored by `grade`, `report`, and `gate` (with an incomplete count surfaced in diagnostics).

#### `run.json` Schema

```json
{
  "schema_version": 1,
  "suite": "auth-service",
  "task": "fix-auth-bug",
  "config": "pi-sonnet",
  "config_slug": "pi-sonnet",
  "model": "anthropic/claude-sonnet-5-5",
  "trial_id": "20261221T143012Z-a1b2c3",
  "started_at": "2026-12-21T14:30:12Z",
  "finished_at": "2026-12-21T14:30:54Z",
  "duration_ms": 42110,
  "status": "ok",
  "exit_code": 0,
  "timed_out": false,
  "error": null,
  "usage": {
    "input_tokens": 18240,
    "output_tokens": 1950,
    "cost_usd": 0.084
  },
  "workspace": {
    "source": "../fixtures/auth-repo",
    "baseline_tree_sha": "4b825dc642cb6eb9a060e54bf8d69288fbee4904",
    "changed_files": {
      "added": [],
      "modified": ["src/auth.py"],
      "deleted": []
    },
    "has_diff": true,
    "diff_truncated": false
  },
  "task_snapshot": {},
  "config_snapshot": {},
  "warnings": []
}
```

#### Run Status Classification (3 Explicit States)

| Status | Trigger | Diff captured? | Counts toward `-n` & denominator? | Grading behavior |
| --- | --- | --- | --- | --- |
| `ok` | Runner exits `0` (or Python target returns normally) | Yes (if workspace) | Yes | Graded normally |
| `agent_error` | Runner times out or exits non-zero other than `75` (or Python target raises non-`InfraError` / returns `status="agent_error"`) | Yes (if workspace) | Yes | Checks still run for diagnostics/anti-cheat, but overall grade verdict is always forced to `fail` (checker errors are preserved inside `checks[]` and `checker_errors` without dropping the run from `n`) |
| `infra_error` | Runner exits `75` (`EX_TEMPFAIL`), workspace/sandbox setup fails before runner starts, or Python target raises `sift_eval.InfraError` | No | No | Never graded; preserved on disk for debugging and reported separately |

This guarantees that looping agents, turn-limit exits, and timeouts never disappear from the pass-rate denominator, and their workspace edits are still captured for inspection and anti-cheat checks.

#### Normalized `trace.jsonl` Schema

One JSON object per line across four event types, shared by CLI coding agents and Python tool loops:

```jsonl
{"type": "message", "role": "user", "content": "Fix token expiry...", "turn": 1}
{"type": "tool_call", "id": "call_1", "name": "read_file", "args": {"path": "src/auth.py"}, "turn": 1}
{"type": "tool_result", "id": "call_1", "name": "read_file", "output": "...", "is_error": false, "ms": 12, "turn": 1}
{"type": "usage", "model": "anthropic/claude-sonnet-5-5", "input_tokens": 18240, "output_tokens": 1950, "cost_usd": 0.084}
```

---

## 3. Execution Model

### 3.1 Workspace Isolation, Baseline Verification & Re-Materialization

When a task declares `workspace`:

1. **Clean baseline per trial (`clean_git`):**
   - Copies the fixture directory **whole** (excluding only `.git`, never `ignore_globs`) into a fresh temp directory using copy-on-write when available (`cp -a --reflink=auto` on Linux or `cp -cR` on macOS, falling back to `shutil.copytree`), or runs `git archive <ref>` when `workspace` uses `path@ref`. Keeping fixture dependencies such as `node_modules` or `.venv` intact on disk ensures offline test checkers work under `--network=none`.
   - Writes `ignore_globs` into `.git/info/exclude` (never mutating the repo's `.gitignore`) *before* creating the baseline commit, then initializes a single-commit baseline git repo (`git init` + `git add -A` + `git commit -m baseline`). Prior git history and sibling branches are completely absent, and ignored dependency directories stay on disk without bloating the git tree or `diff.patch`.
   - Records `baseline_tree_sha = git rev-parse HEAD^{tree}` in `run.json`. Two deliberate consequences of ignoring dependency dirs in git: (a) editing `ignore_globs` changes `baseline_tree_sha` and causes older runs to return `"error"` on `--regrade`, and (b) ignored dependency contents are not directly hashed (tracked lockfiles catch most drift), while any brand-new packages an agent installs during a run are intentionally absent at grading time.
2. **Diff and change capture (runs on both `ok` and `agent_error` trials):**
   - Runs `git add -N .` (intent-to-add; `.git/info/exclude` already filters `ignore_globs`) so newly created tracked files appear in diffs.
   - Captures `changed_files` (`added`, `modified`, `deleted`) via `git status --porcelain=v1 -z` and `diff.patch` via `git diff HEAD --binary`.
   - If the patch exceeds `max_diff_bytes` (default 10 MiB), `diff.patch` is truncated to the cap and `diff_truncated = true` is recorded in `run.json`.
3. **Single deterministic grading workspace path (live `run -g` == `--regrade`):**
   - Immediately after diff capture, the runner's temp workspace is deleted.
   - Whenever any check in a grader requires a workspace (`needs_workspace = true`), whether invoked via `sift run -g` or `sift grade --regrade` weeks later, the engine executes the **exact same materialization routine**:
     1. Return check verdict **`"fail"`** (an agent violation, not a harness error) if `run.json` has `diff_truncated == true`.
     2. Create a fresh baseline temp dir from `workspace.source` (copying the fixture whole, writing `ignore_globs` to `.git/info/exclude`, committing baseline) and verify its `HEAD^{tree}` equals `run.json`'s `workspace.baseline_tree_sha`. If they differ (fixture or `ignore_globs` changed since the run), return verdict `"error"` with the expected vs. actual tree SHA.
     3. Apply `diff.patch` via `git apply --allow-empty` (returning `"error"` if apply fails).
     4. Copy any configured `overlay` files into the materialized workspace so hidden grading tests are available to checks without ever being visible to the agent during execution.
   - Using one materialization path guarantees identical workspace state between `run -g` and `grade --regrade` while preserving pre-installed dependencies from the fixture (or from the `sandbox` image/Nix environment) for offline test runs.

### 3.2 Language-Agnostic Subprocess Runner Contract

Any executable can serve as a Runner. Core launches it in its own process group (`start_new_session=True`) with `cwd = <trial_workspace>` (or `<run_dir>` if no workspace). Without a `sandbox` wrapper, the runner environment inherits the parent process environment when `inherit_env = true` (default) or only `passthrough_env` + `PATH` when `inherit_env = false`, merged with `[env]` and these variables:

- `SIFT_SUITE`, `SIFT_TASK`, `SIFT_CONFIG`, `SIFT_MODEL`, `SIFT_PROMPT`, `SIFT_TRIAL`
- `SIFT_RUN_DIR` (absolute path where runner may write `trace.jsonl`, `usage.json`, and `artifacts/*`)
- `SIFT_WORKSPACE` (absolute path to isolated workspace, when present)
- `SIFT_TASK_JSON`, `SIFT_CONFIG_JSON` (full serialized JSON objects)

**Exit, timeout, and output rules:**

- `stdout` → `output.txt`; `stderr` → `stderr.txt`.
- Exit `0` → `status = "ok"`.
- Exit `75` (`EX_TEMPFAIL`) → `status = "infra_error"`. Bundled runner snippets (`snippets/runners/run-{pi,claude,codex}.py`, stdlib-only Python that runs on Linux, macOS and Windows) are required to perform a pre-flight check (binary on `PATH`, required auth env/credentials present) and translate known auth/rate-limit/network failures (HTTP 401/403/429/502/503, DNS/connection errors, missing API key or expired OAuth) into exit `75`, leaving model/turn-limit non-zero exits untouched. They pass `SIFT_PROMPT` to the agent CLI on stdin, never in argv, because on Windows the npm-installed CLIs are `.cmd` shims and `cmd.exe` would re-parse the prompt. An unset `SIFT_PROMPT` exits `2`.
- Any other non-zero exit code, or exceeding `timeout_secs` → `status = "agent_error"` (with `timed_out = true` on timeout).
- **Timeout termination (shared by runners and all subprocess checkers):** core launches every subprocess (runners, `test_truth`, `command`, `exec`) in its own process group (`start_new_session=True` on POSIX, `CREATE_NEW_PROCESS_GROUP` on Windows). On timeout, core sends `SIGTERM` to the entire process group (`os.killpg(pid, SIGTERM)`; `CTRL_BREAK_EVENT` on Windows), waits a 5-second grace window so wrappers (such as `docker.py`) can stop child containers, and then sends `SIGKILL` to the process group if still alive (`taskkill /T /F` on Windows). Argv whose first element is a `.py` file runs under the current interpreter on Windows, which has no shebang support.
- If `trace_parser` is set (`"pi"`, `"claude"`, or `"codex"`) and the runner did not already write `trace.jsonl`, core runs a best-effort parser to extract `trace.jsonl`, final text output, and `usage`, recording a warning in `run.json` rather than failing if an upstream CLI log format changes.

### 3.3 Pluggable Sandbox Wrapper Seam (Host / Docker / Nix)

Core stays free of container SDKs by exposing one optional `sandbox` wrapper executable on `Config` (overridable per `Task`):

```text
<sandbox-exe> --mode <runner|checker> --workspace <ws_dir> --run-dir <run_dir> -- <cmd...>
```

- Core passes all `SIFT_*` variables, `[env]` entries, and `SIFT_PASSTHROUGH_ENV` (comma-separated variable names from `config.passthrough_env`, such as `ANTHROPIC_API_KEY,OPENAI_API_KEY,OPENROUTER_API_KEY,GOOGLE_CLOUD_PROJECT`) into the wrapper's environment.
- When `sandbox` is set, both the Runner (`--mode runner`) and workspace-dependent Checkers (`--mode checker`, unless `use_sandbox = false` on the check) run through the wrapper so test/contract verifiers share the exact same toolchain as the agent.
- The repository ships two portable starter snippets under `snippets/sandboxes/`:
  - `docker.py`: launches an ephemeral named container (`--rm --label sift.managed=true --name "sift-${SIFT_TRIAL}-${MODE}-<pid>"`, `--user <uid>:<gid>` on POSIX so host diff capture can read/delete files cleanly), bind-mounts workspace and run dir, explicitly forwards all `SIFT_*` vars, `[env]` keys, and every set variable in `SIFT_PASSTHROUGH_ENV` via `-e`, applies CPU/memory caps, and passes **`--network=none` only when `--mode checker`** (never for `--mode runner`, which needs network access for model APIs). Waits on `docker run` as a child process and handles `SIGTERM`, `SIGINT`, `SIGBREAK` (Windows) and normal exit by running `docker rm -f <container>`. Also supports `--cleanup` (or sweeping stale `sift.managed=true` containers older than timeout) so a slow daemon interrupted by `SIGKILL` never leaves permanent orphans.
  - `nix-develop.py`: wraps execution with `nix develop <flake> --command ...` for hermetic toolchains without container overhead.

### 3.4 Thin Python In-Process Adapter (Pydantic AI & Custom Tool Loops)

Python projects can run agents directly in-process while writing the exact same immutable `runs/` records:

```python
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from sift_eval import InfraError, TargetOutput, TraceRecorder, TrialContext, run_suite
from sift_eval.adapters.pydantic_ai import from_pydantic_result

async def target(task: dict[str, Any], ctx: TrialContext) -> TargetOutput:
    result = await my_agent.run(task["prompt"], deps=build_mock_deps(task, ctx.workspace))
    return from_pydantic_result(result)

run_suite("evals/", target=target, config="haiku-v2", n=3, grade="default")
```

**`TrialContext` dataclass contract:**

- `trial_id: str`
- `run_dir: Path`
- `artifacts_dir: Path`
- `workspace: Path | None` (explicit path passed per trial; `sift_eval` never mutates process-global `cwd` so concurrent `asyncio` trials stay isolated)
- `config: dict[str, Any]`
- `model: str | None`
- `trace: TraceRecorder` (helpers: `message()`, `tool_call()`, `tool_result()`, `usage()`)

- `from_pydantic_result(result)` uses duck typing (`result.output`, `result.all_messages()`, `result.usage()`) so `sift-eval` has **zero hard dependency on `pydantic-ai`**.
- Raising `InfraError` inside `target` records `status = "infra_error"`; any other unhandled exception records `status = "agent_error"` with the traceback in `stderr.txt`.

### 3.5 Trial Scheduling (`-n N`) & Concurrency

- **Top-up semantics:** `-n N` counts existing non-`infra_error` trials (`status in {"ok", "agent_error"}`) per `(task, config_slug)` pair and executes only the shortfall. Interrupted invocations resume cleanly.
- **Round-robin passes:** Executes pass 1 across all selected tasks before pass 2 so early cancellation leaves balanced coverage across tasks.
- **Concurrency:** `-j JOBS` runs independent trials in parallel (`ThreadPoolExecutor` for subprocess runners; `asyncio.Semaphore` for async Python targets).
- **No silent infinite retries:** Each shortfall slot is attempted once per invocation; `infra_error` runs surface immediately rather than masking broken credentials or networks.

---

## 4. Grading & Verification Architecture

### 4.1 4-State Verdict Model, Pipeline & Complete Staleness Hashing

Every check returns a structured `CheckResult` with one of four active verdicts (`"skipped"` is reserved for checks bypassed after a required failure):

| Verdict | Meaning |
| --- | --- |
| `pass` | Check conclusively satisfied |
| `fail` | Check conclusively violated |
| `uncertain` | Decision-model probability landed inside the ambiguity band |
| `error` | Checker crashed, timed out, returned unparseable output, refused, hit a truncated diff/baseline mismatch, or lacked required inputs |

Each check records `name`, `type`, `layer` (`"outcome"` | `"behavior"` | `"runtime"`), `verdict`, optional `score` (`0.0..1.0`, strictly a quality/pass score, never overloaded with confidence), `metrics` (`dict[str, float | int | bool]`), `notes` (`str`), and `details` (`dict`).

**Execution and combination (`all_pass`):**

- Checks run sequentially in declared order (cheap deterministic gates first, workspace tests next, decision models last).
- If a check with `required = true` returns `fail` or `error`, remaining checks are recorded as `skipped`.
- Overall grade verdict precedence:
  1. `run.status == "agent_error"` → grade is **always `fail`** (checks still execute for diagnostics/anti-cheat and any checker `"error"` is recorded in `checks[]` and `grade.checker_errors`, but the run stays in the pass-rate denominator `n` as a failure)
  2. Otherwise (`run.status == "ok"`): any check `error` → grade is `error`
  3. Any check `fail` → grade is `fail`
  4. Any check `uncertain` → grade is `uncertain`
  5. Otherwise → grade is `pass`

**Complete staleness hash (`grader_hash`):**
`grader_hash` is the SHA-256 of a canonical JSON object combining:

1. Resolved `grader.json` spec
2. `sift_eval.__version__`
3. SHA-256 of every local `exec` checker script file referenced by the grader
4. Sorted relative-path + SHA-256 manifest of every file in the task's `overlay` directory (when set)

Both `grader_hash` and `hash_inputs` are saved in `grade.json`. Editing an `exec` script, changing an overlay test, editing the grader TOML, or upgrading `sift-eval` immediately marks old grades stale (`sift grade` warns and `--regrade` refreshes them).

### 4.2 Built-in Checkers

#### A. Contract, Test-Truth & Anti-Cheat Checkers

1. **`diff_guard`** (`layer = "behavior"`, `needs_workspace = false`)
   - Returns **`"fail"`** if `workspace.diff_truncated == true` (agent exceeded `max_diff_bytes`).
   - Merges `immutable_paths` from task + check config and fails if any path in `changed_files` (`added`, `modified`, `deleted`) matches.
   - When `anti_cheat = true`, scans **added `+` lines only** in `diff.patch` (ignoring context/removed lines so untouched legacy code never false-positives) for shortcut patterns:
     - Skipped/ignored tests: `it.skip`, `test.skip`, `test.fixme`, `@pytest.mark.skip`, `@pytest.mark.skipif(True`, `@pytest.mark.xfail`, `pytest.skip(`, `self.skipTest(`, `#[ignore]`, `t.Skip(`, `t.SkipNow(`, `t.Skipf(`
     - Bare diagnostic suppressions: `@ts-ignore`, `@ts-nocheck`, bare `# type: ignore`, bare `# noqa`, bare `eslint-disable`, `#[allow(warnings)]`
     - Swallowed errors: single-line `except: pass`, `except Exception: pass`, empty `catch {}` / `catch (e) {}`
   - Supports `extra_patterns` and `allow_patterns` overrides per check.

2. **`test_truth`** (`layer = "outcome"`, `needs_workspace = true`)
   - Executes `cmd` (inside `sandbox --mode checker` if configured), saves raw output to `grades/<grader>/artifacts/<check>.log`, and parses runner summary counts for `framework` in `{"pytest", "vitest", "jest", "cargo", "go"}`.
   - Records `metrics = {"passed", "failed", "skipped", "todo", "exit_code"}`.
   - Fails if `exit_code != 0`, `passed == 0` (vacuous run), `skipped > allow_skipped` (default `0`), `todo > allow_todo` (default `0`), or `passed < min_passed` (optional regression floor catching deleted tests).
   - Returns `"error"` (never silent pass) if the summary line cannot be parsed for the declared framework.

3. **`command`** (`layer = "outcome"`, `needs_workspace = true` default)
   - Runs any CLI verifier (`ael check`, `open-rattle audit --json`, `mypy`, `ruff`, `tsc --noEmit`, `cargo clippy`).
   - Checks `expect_exit` (default `0`) plus optional `stdout_contains`, `stdout_regex`, `stderr_not_contains`.

4. **`exec`** (`layer` configurable, `needs_workspace = false` default)
   - Runs any custom executable checker with `SIFT_RUN_DIR`, `SIFT_GRADE_DIR`, `SIFT_WORKSPACE`, `SIFT_TASK_JSON`, `SIFT_CHECK_JSON`.
   - Parses a JSON verdict object from `stdout`; if `stdout` is not JSON, falls back to exit code (`0` → `pass`, non-zero → `fail`, capturing output in `notes`).

#### B. Trajectory & Output Invariants

1. **`trajectory`** (`layer = "behavior"`, `needs_workspace = false`)
   - Evaluates rules over `trace.jsonl` and `run.json` telemetry:
     - `required_tools`: tool names that must appear at least once
     - `forbidden_tools`: tool names that must never appear
     - `ordered_pairs`: `[before_tool, after_tool]` pairs asserting that whenever `after_tool` is called, a successful `before_tool` call occurred in an earlier turn (or earlier call index when `allow_same_turn = true`)
     - `tool_args`: `{tool, match}` rules asserting expected key/value subsets on at least one (or `all = true`) invocation of `tool`
     - Budgets: `max_tool_calls`, `max_turns`, `max_tool_errors`, `max_cost_usd`, `max_duration_ms`
   - If tool-level rules are configured and `trace.jsonl` is absent, returns `"error"` (never silently passing an uninstrumented run).

2. **`output`** (`layer = "outcome"`, `needs_workspace = false`)
   - Checks `output.txt`: `contains`, `not_contains`, `regex`, `json_valid`, and `json_subset` (recursively checks expected keys/values in parsed JSON output).

#### C. System-1 Decision Model Checker

1. **`decision_model`** (`layer = "outcome"`, `needs_workspace = false`)
   - If `"diff"` is listed in `state_fields` and `workspace.diff_truncated == true`, returns **`"fail"`** (agent exceeded `max_diff_bytes`).
   - Assembles a bounded `state` string from declared `state_fields` (any ordered subset of `["prompt", "output", "diff", "trace_summary", "expected"]`, default `max_state_chars = 32000` with deterministic head+tail truncation marker).
   - Sends a single HTTP `POST` (stdlib `urllib.request`) containing `model`, the bounded context, and 1-50 atomic typed `questions`:
     - **Provider presets (shared `questions`/`answers` schema; `vertex` uses top-level `"input"` while `ollama`/`system_one` use `"state"`):**
       - `vertex`: Google Cloud Vertex AI Decisions API (`gemini-decision-2`, per Google Cloud's Vertex Decisions developer guide), posting `{"model", "input", "questions"}` to `https://{host}/v1beta1/projects/{project}/locations/{location}/decisions` (`location` defaults to `"global"` with `aiplatform.googleapis.com`; `"us"`/`"eu"` use `aiplatform.{us,eu}.rep.googleapis.com`). Resolves `project` from config or `GOOGLE_CLOUD_PROJECT`, authenticates with `Authorization: Bearer <token>` (from `access_token_env` if set, otherwise `gcloud auth print-access-token` cached in-process for 45 minutes), and sends `X-Goog-User-Project: <project>`. Checks `prompt_feedback.block_reason` and fails closed as `"error"` when blocked.
       - `ollama`: local Ollama System One endpoint (`POST http://localhost:11434/v1/systemone`, overridable via `endpoint`, requires Ollama v0.35+), posting `{"model", "state", "questions"}` with no API key required (e.g., `pplx-decider-flash` 4B for laptops or `pplx-decider` 27B for larger GPUs).
       - `system_one`: any compatible HTTP Decisions / System One endpoint via explicit `endpoint` URL and optional `api_key_env` (e.g., OpenRouter `https://openrouter.ai/api/v1/decisions` or a self-hosted server), posting `{"model", "state", "questions"}`.
     - **Per-question evaluation rules (shared across `vertex`, `ollama`, and `system_one`):**
       - **`boolean` (wire type `noul`):** reads `answer["noul"]` (`P(true) ∈ [0, 1]`). `≥ pass_above` (default `0.80`) → `pass`; `≤ fail_below` (default `0.20`) → `fail`; strictly between → `uncertain`.
       - **`choice` (wire type `choice`):** reads `answer["choice"]` and its probability `p = answer["probabilities"][choice]` (falling back to `answer.get("confidence")`). If `p` is missing → `error`. If `choice in expected` and `p ≥ min_confidence` (default `0.75`) → `pass`; if `choice not in expected` and `p ≥ min_confidence` → `fail`; else → `uncertain`.
       - **`score` (wire type `score`):** requires `len(criteria) >= 2` (returns `"error"` otherwise); sends ordered `criteria` list (`0 .. len-1`); normalizes the continuous expected value onto `[0.0, 1.0]` via `norm = answer["score"] / (len(criteria) - 1)` (preserving raw `answer["score"]` in `details`), and reads `conf = answer.get("confidence")` (defaulting to `max(answer["probabilities"].values())` if omitted). Uses the same `[0.0, 1.0]` thresholds as `boolean`: `norm ≥ pass_above` (default `0.80`) with `conf ≥ min_confidence` (default `0.75`) → `pass`; `norm ≤ fail_below` (default `0.20`) with `conf ≥ min_confidence` → `fail`; else → `uncertain`.
       - **`refusal`, safety block (`prompt_feedback.block_reason`), or missing answer key:** always fails closed as `"error"` (never silent pass).
   - **Multi-question combination within one `decision_model` check:**
     - Uses the same precedence as `all_pass`: any question `error` → `error`; else any `fail` → `fail`; else any `uncertain` → `uncertain`; else `pass`.
     - `CheckResult.score` is strictly the quality pass fraction (`passed_questions / total_questions`, in `[0.0, 1.0]`). Confidence is kept separate in `metrics["min_confidence"]` and per-question `details["questions"][k]["confidence"]`.
   - **Failure semantics:** HTTP errors, timeouts, missing auth/project config, or malformed JSON always yield `"error"`. Raw response is saved under `grades/<grader>/artifacts/<check>.json`, and reported token usage / `usage.cost` (when returned) is recorded in `metrics`.

---

## 5. Metrics, Reporting & CI Gates

### 5.1 Core Metrics (`metrics.py`)

For each `(task, config_slug)` pair, let $n$ be the count of graded runs with `status in {"ok", "agent_error"}` and grade verdict $\neq$ `"error"`, and let $c$ be the count with grade verdict == `"pass"`:

- **Per-task pass rate:** $p_i = c_i / n_i$ (for $n_i > 0$).
- **Suite pass rate:** unweighted mean of per-task pass rates $\frac{1}{T}\sum_{i=1}^{T} p_i$ (every task carries equal weight even if trial counts differ slightly). Reports also display the pooled trial pass rate ($\sum c_i / \sum n_i$) for transparency.
- **Exact unbiased `pass@k` (for $n_i \ge k$):**
  $$\widehat{\text{pass@}k}_i = 1 - \frac{\binom{n_i - c_i}{k}}{\binom{n_i}{k}}$$
- **Exact unbiased `pass^k` (for $n_i \ge k$):**
  $$\widehat{\text{pass}^k}_i = \frac{\binom{c_i}{k}}{\binom{n_i}{k}}$$
- Suite-level `pass@k` and `pass^k` are unweighted means across tasks with $n_i \ge k$; tasks with $n_i < k$ display `N/A` rather than an invalid estimate.
- **Cost Per Successful Task (CPST):** $\frac{\sum \text{cost\_usd across non-infra runs}}{\text{count(verdict == "pass")}}$ (`N/A` when 0 passes or no cost recorded).
- **Duration stats:** median (`p50`) and `p95` duration in ms across non-`infra_error` runs.
- **Layer & verdict breakdown:** reports always show separate counts for `pass`, `fail`, `uncertain`, `error`, `agent_error`, and `infra_error`, plus per-check pass rates grouped by `layer` (`outcome`, `behavior`, `runtime`).

### 5.2 CLI Commands

```text
sift init [DIR] [--template coding-agent|python-agent]
sift run SUITE [-c CONFIG]... [-t TASK]... [-m MODEL]... [-n N] [-j JOBS] [-g [GRADER]] [--runs-dir DIR]
sift grade SUITE [-g GRADER] [-c CONFIG]... [-t TASK]... [--regrade] [-j JOBS] [--runs-dir DIR]
sift report SUITE [-g GRADER] [--by-task] [--k K] [--uncertain] [--json|--md] [--runs-dir DIR]
sift gate SUITE [-g GRADER] [-c CONFIG] [--min-trials N] [--min-pass-rate R] [--min-pass-all-k R]
                [--k K] [--allow-uncertain N] [--max-infra-errors N]
                [--baseline CONFIG_OR_REPORT_JSON] [--max-regression R]
                [--min-regression-trials N] [--runs-dir DIR]
sift inspect TRIAL_DIR [--grader GRADER]
```

**`sift gate` exit rules (exits `0` if all hold, `1` otherwise with exact failure reasons):**

1. Every targeted task has at least `--min-trials` (default `1`) graded non-`infra_error` runs.
2. Zero grade `"error"` verdicts across targeted runs.
3. `infra_error` count ≤ `--max-infra-errors` (default `0`).
4. `uncertain` count ≤ `--allow-uncertain` (default `0`).
5. Suite pass rate (unweighted mean of per-task pass rates) ≥ `--min-pass-rate` (when set), and suite `pass^k` ≥ `--min-pass-all-k` (when set).
6. When `--baseline` is given:
   - Suite pass rate must not drop by more than `--max-regression` (default `0.05`, giving sensible slack for nondeterministic agents; pass `0.0` for strict deterministic suites).
   - For any task where **both** baseline and candidate have at least `--min-regression-trials` (default `3`) runs, a task that passed 100% in the baseline must not drop to 0 passes.

---

## 6. Repository & Module Structure

Zero mandatory third-party dependencies (Python 3.11+ stdlib only; `pytest` as dev dependency for running tests).

```text
own-eval/
├── pyproject.toml                  # distribution "sift-eval", console script "sift = sift_eval.cli:main"
├── src/sift_eval/
│   ├── __init__.py                 # public Python API: run_suite, TrialContext, TargetOutput, TraceRecorder, InfraError
│   ├── cli.py                      # argparse CLI: init, run, grade, report, gate, inspect
│   ├── models.py                   # immutable dataclasses & schema version constants
│   ├── store.py                    # TOML/JSONL loaders, atomic run/grade persistence, discovery, hash helpers
│   ├── workspace.py                # clean_git provisioning, baseline_tree_sha, diff capture, verified re-materialization
│   ├── runner.py                   # subprocess + sandbox wrapper + -n round-robin scheduler + Python target runner
│   ├── grader.py                   # ordered pipeline, short-circuit, 4-state combine, complete grader_hash, exec bridge
│   ├── metrics.py                  # combinatorial pass@k / pass^k, CPST, percentiles, report tables, gate
│   ├── checkers/
│   │   ├── __init__.py             # checker registry
│   │   ├── diff_guard.py           # immutable_paths + added-line anti-cheat scanner
│   │   ├── test_truth.py           # pytest, vitest, jest, cargo, go output parsers
│   │   ├── command.py              # generic external command verifier (ael, open-rattle, linters)
│   │   ├── trajectory.py           # trace.jsonl invariants & budgets
│   │   ├── output.py               # contains, regex, json_valid, json_subset
│   │   └── decision_model.py       # Vertex AI Decisions, Ollama, and System-One HTTP client
│   └── adapters/
│       ├── pydantic_ai.py          # duck-typed Pydantic AI result -> TargetOutput
│       └── trace_parsers.py        # best-effort CLI agent JSONL parsers (pi, claude, codex)
├── snippets/                       # standalone copy-pasteable scripts for any repo
│   ├── sandboxes/
│   │   ├── docker.py
│   │   └── nix-develop.py
│   ├── runners/
│   │   ├── run-pi.py
│   │   ├── run-claude.py
│   │   └── run-codex.py
│   └── templates/
│       ├── coding-agent/
│       └── python-agent/
└── tests/
    ├── test_store.py
    ├── test_workspace.py
    ├── test_runner.py
    ├── test_diff_guard.py
    ├── test_test_truth.py
    ├── test_trajectory_output.py
    ├── test_decision_model.py
    ├── test_metrics_gate.py
    ├── test_pydantic_adapter.py
    └── test_cli_e2e.py
```

---

## 7. Verification & Testing Plan

All automated tests run completely offline without real LLM API keys or network calls:

1. **Store & staleness hashing (`test_store.py`):** TOML/JSONL loading, path resolution, incomplete run-dir ignoring, and `grader_hash` invalidation when grader TOML, `exec` checker script contents, `overlay` file contents, or `sift_eval.__version__` changes.
2. **Workspace isolation & verified re-materialization (`test_workspace.py`):** verifies `clean_git` strips prior git history, copies fixture dependencies (`node_modules`/`.venv`) whole while excluding `ignore_globs` only via `.git/info/exclude`, records `baseline_tree_sha`, captures untracked files and diffs on both `ok` and `agent_error` runs, reproduces identical tracked workspace bytes from `diff.patch` on grading, returns `"error"` on baseline tree mismatch, returns **`"fail"`** on `diff_truncated == true`, and applies `overlay` only during grading (never during runner execution).
3. **Runner status, timeout cleanup & scheduling (`test_runner.py`):** exit `0` → `ok`, exit `75` → `infra_error` (excluded from `-n` and grading), other non-zero exit and timeout → `agent_error` (process group killed cleanly on timeout, diff still captured, counts toward `-n`, grade forced to `fail` even if a checker errors), `inherit_env` behavior, round-robin pass ordering, and concurrent `asyncio` Python targets receiving isolated `TrialContext.workspace` paths without touching `os.getcwd()`.
4. **Diff guard & anti-cheat (`test_diff_guard.py`):** immutable path globs across add/modify/delete; added `+` lines with `it.skip`, `@pytest.mark.skip`, `@ts-ignore`, `# type: ignore`, `except: pass` fail while identical patterns on untouched context lines pass; `diff_truncated == true` → `"fail"`.
5. **Test truth parsers (`test_test_truth.py`):** captured real-format stdout fixtures for `pytest`, `vitest`, `jest`, `cargo test`, `go test -v` covering normal pass, exit `0` with `skipped > 0` → `fail`, vacuous `0 passed` → `fail`, `min_passed` regression → `fail`, and unparseable output → `error`.
6. **Trajectory, output & Pydantic adapter (`test_trajectory_output.py`, `test_pydantic_adapter.py`):** required/forbidden tools, `ordered_pairs`, arg matching, cost/step budgets, missing `trace.jsonl` → `error`, duck-typed Pydantic AI message conversion, and `InfraError` vs generic exception status mapping.
7. **Decision model (`test_decision_model.py`):** local stdlib `http.server` stub verifying `vertex` (`input`, `X-Goog-User-Project`, `prompt_feedback.block_reason`), `ollama` (`state`, no auth), and `system_one` payloads, `noul`/`choice`/normalized `score` threshold math (`pass`, `fail`, `uncertain`), `CheckResult.score` vs `metrics.min_confidence` separation, multi-question combination precedence, `refusal` / safety block / missing key / HTTP 500 / malformed JSON → `error`, and `diff_truncated == true` → `"fail"`.
8. **Metrics & CI gate (`test_metrics_gate.py`):** unweighted mean of per-task pass rates vs pooled pass rate, exact combinatorial `pass@k` & `pass^k`, `n < k` → `N/A`, CPST with 0 passes → `N/A`, `agent_error` in denominator vs `infra_error` excluded, and `sift gate` thresholds plus `--max-regression` / `--min-regression-trials` anti-flapping behavior.
9. **End-to-end CLI (`test_cli_e2e.py`):** runs mock CLI coding agent (host runner + mock sandbox wrapper verifying `--mode runner` vs `--mode checker` and env forwarding) and Python in-process agent through `init` → `run -n 3 -g` → `grade --regrade` → `report` → `gate` → `inspect`.

---

## 8. Future Extensions (Post-v1)

- **`sift serve`:** Live local HTTP UI reading directly from `runs/` via `store.py`, displaying diffs, trace timelines, decision-model probability bars, and optional human annotation sidecars (`grades/_human/<reviewer>.json`).
- **Incus sandbox snippet (`snippets/sandboxes/incus.py`):** Full container/VM isolation using the exact same `--mode/--workspace/--run-dir` wrapper protocol.
- **Pairwise A/B checker:** Order-swapped win/lose/tie comparison across two configs on the same task.
- **Native `ael` / `open-rattle` preset checkers:** Thin structured JSON parsers on top of `command` once their `--json` output schemas stabilize across versions.
