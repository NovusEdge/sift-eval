# `sift` — Portable, Contract-First AI & Agent Evaluation Framework

**Date:** 2026-12-21
**Status:** Design Spec (Draft for Review)

## 1. Overview & Goals

`sift` is a lightweight, language-agnostic evaluation frame backed by a zero-dependency Python 3.11+ CLI and a library of portable snippets. It is built to carry cleanly across repositories and evaluate two primary workloads through **one unified on-disk contract**:

1. **CLI coding agents** (`pi`, `claude`, `codex`, custom shell/Docker/Nix/Incus runners) operating in isolated workspaces with real filesystem/git/test side effects.
2. **Custom tool-using agents in code** (e.g., Pydantic AI agent loops or arbitrary Python tool loops) running in-process with mocks or fault injection.

### Core Design Principles

- **Decoupled execution and grading:** Trials write immutable run directories on disk (`run.json`, `output.txt`, `trace.jsonl`, `diff.patch`). Graders run separately (`sift grade` / `--regrade`) so new checks and rubrics iterate at $0 agent inference cost.
- **Deterministic & contract-first verification:** Push grading out of flaky prose judges into hard checks—test-runner output truth parsing (catching hidden skips/todos), git-diff anti-cheat & immutable-path guards (inspired by Rattle / `open-rattle`), external AST/contract verifiers (such as `ael check`), and pure-code trajectory invariants.
- **System-1 Decision Models over prose LLM judges:** Replace free-text LLM-as-a-judge prompts with atomic typed questions (`boolean`, `choice`, `score`) returning calibrated probabilities and explicit uncertainty bands (`pass` / `fail` / `uncertain` / `error`), with an optional escalation hook for ambiguous cases only.
- **Infra failures are never agent failures:** Harness crashes, timeouts, and checker errors are tracked separately from model verdicts and excluded from pass rates.
- **CLI first, live local web UI later:** Immutable, atomically written JSON/JSONL records on disk serve as the sole source of truth so a future `sift serve` UI can read existing runs with zero schema changes.

### Explicit Non-Goals (v1)

- No SaaS backend, telemetry database, or hosted dashboard.
- No built-in container/VM orchestrator SDKs (Docker, Nix, and Incus live as small pluggable wrapper scripts).
- No generic "helpfulness/coherence" metric catalog.
- No live web UI (`sift serve`) or pairwise A/B judge in v1 (the on-disk format supports adding both cleanly later).

---

## 2. Authoring Layout & On-Disk Contract

### 2.1 Suite Layout in Any Repository

Authoring files use **TOML** (parsed via Python 3.11+ stdlib `tomllib`) with **JSON** accepted interchangeably anywhere TOML is supported, plus **JSONL** for bulk task datasets.

```text
evals/
├── eval.toml               # suite metadata and defaults
├── tasks/                  # *.toml, *.json, or *.jsonl task definitions
│   └── fix-auth-bug.toml
├── configs/                # *.toml or *.json runner/model configurations
│   └── pi-sonnet.toml
├── graders/                # *.toml or *.json ordered check pipelines
│   └── default.toml
├── runners/                # optional repo-local executable runners (any language)
├── checkers/               # optional repo-local executable checkers (any language)
└── runs/                   # gitignored immutable run/grade records (or external --runs-dir)
```

Relative paths inside `eval.toml`, tasks, configs, and graders resolve relative to the file declaring them (unless absolute or a bare executable name on `PATH`).

#### `eval.toml`

```toml
name = "auth-service"
description = "Regression and capability evals for auth fixes and support agents"
default_config = "default"
default_grader = "default"
runs_dir = "runs"           # relative to eval.toml; overridable via --runs-dir
```

#### Task Schema (`tasks/*.toml`, `tasks/*.json`, or rows in `tasks/*.jsonl`)

```toml
name = "fix-auth-bug"                       # required; unique within suite ([A-Za-z0-9._-]+)
prompt = """Fix token expiry validation in src/auth.py without modifying tests."""
workspace = "../fixtures/auth-repo"         # optional: dir path, or "<git_repo>@<ref>"
workspace_mode = "clean_git"                # "clean_git" (default) | "git_worktree" | "none"
immutable_paths = ["tests/**", ".ael/**"]   # optional: glob patterns enforced by diff_guard
overlay = "../verifiers/fix-auth-bug"       # optional: files overlaid AFTER agent exits, BEFORE checks
tags = ["regression", "auth"]               # optional: filtering and reporting metadata

[expected]                                  # optional: arbitrary task-specific reference data
# e.g. action = "refunded"
```

#### Config Schema (`configs/*.toml` or `configs/*.json`)

```toml
name = "pi-sonnet"
runner = "../runners/run-pi.sh"             # executable path (omitted when invoked via Python API)
model = "anthropic/claude-sonnet-4-5"       # optional default model (overridable with -m)
sandbox = "../sandboxes/docker.sh"          # optional wrapper executable
trace_parser = "pi"                         # "none" (default) | "pi" | "claude" | "codex"
timeout_secs = 300                          # per-trial runner timeout
ignore_globs = [".git", "__pycache__", ".venv", "node_modules", ".pytest_cache"]

[env]                                       # optional extra env vars passed to runner
# FOO = "bar"
```

### 2.2 Immutable Run & Grade Layout on Disk

All machine-written files are plain **JSON / JSONL** so any tool (`jq`, Python, Node, Go, or a future `sift serve` web UI) can consume them without dependencies:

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
        └── artifacts/      # optional checker outputs (raw test logs, raw decision-model JSON)
```

**Naming & atomicity rules:**
- `<config_slug>` is `<config>` when using the config's default model, or `<config>@<slugified-model>` when overridden via `-m MODEL`, preventing collisions across model sweeps.
- `<trial_id>` is `YYYYMMDDTHHMMSSZ-<6-char-hex>` (timestamp-sortable and safe under concurrency).
- `run.json` and `grade.json` are written **last** via same-directory temp file + `os.replace`. Incomplete directories lacking `run.json` are ignored by `grade`, `report`, and `gate` (with a count surfaced in diagnostics).

#### `run.json` Schema

```json
{
  "schema_version": 1,
  "suite": "auth-service",
  "task": "fix-auth-bug",
  "config": "pi-sonnet",
  "config_slug": "pi-sonnet",
  "model": "anthropic/claude-sonnet-4-5",
  "trial_id": "20261221T143012Z-a1b2c3",
  "started_at": "2026-12-21T14:30:12Z",
  "finished_at": "2026-12-21T14:30:54Z",
  "duration_ms": 42110,
  "status": "ok",
  "exit_code": 0,
  "error": null,
  "usage": {
    "input_tokens": 18240,
    "output_tokens": 1950,
    "cost_usd": 0.084
  },
  "workspace": {
    "source": "../fixtures/auth-repo",
    "mode": "clean_git",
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

`status` is strictly `"ok"` or `"infra_error"`. An `"infra_error"` trial is preserved on disk for debugging, never graded, excluded from pass-rate denominators, and never counts toward `-n` sample targets.

#### Normalized `trace.jsonl` Schema

One JSON object per line across four event types, shared by both CLI coding agents and Python tool loops:

```jsonl
{"type": "message", "role": "user", "content": "Fix token expiry...", "turn": 1}
{"type": "tool_call", "id": "call_1", "name": "read_file", "args": {"path": "src/auth.py"}, "turn": 1}
{"type": "tool_result", "id": "call_1", "name": "read_file", "output": "...", "is_error": false, "ms": 12, "turn": 1}
{"type": "usage", "model": "anthropic/claude-sonnet-4-5", "input_tokens": 18240, "output_tokens": 1950, "cost_usd": 0.084}
```

---

## 3. Execution Model

### 3.1 Workspace Isolation, Diff Capture & Re-Materialization

When a task declares `workspace`:

1. **Provisioning per trial:**
   - `clean_git` *(default)*: copies the directory (or runs `git archive <ref>` when `workspace` uses `path@ref`) into a fresh temp directory, excluding `.git` and configured `ignore_globs`, initializes a single-commit baseline git repo (`git init` + `git add -A` + `git commit -m baseline`). Prior git history is stripped so agents cannot inspect past commits or earlier trials.
   - `git_worktree`: creates an isolated detached worktree for tasks that explicitly require repository history.
2. **Diff & change capture (when runner exits `0`):**
   - Writes `ignore_globs` to `.git/info/exclude` (never mutating the repo's `.gitignore`).
   - Runs `git add -N .` (intent-to-add) so newly created untracked files appear in diffs.
   - Captures `changed_files` (`added`, `modified`, `deleted`) via `git status --porcelain=v1 -z` and `diff.patch` via `git diff HEAD --binary` (capped at 10 MiB; sets `diff_truncated = true` if exceeded).
3. **Post-run verifier overlay (optional):**
   - If `overlay` is configured on the task or grader, overlay files are copied into the workspace *after* the agent finishes and *before* workspace checkers run, keeping hidden grading tests invisible to the agent.
4. **Live grading vs. `--regrade` re-materialization:**
   - When running `sift run -g`, workspace-aware checkers execute directly on the live trial workspace before temp-dir cleanup.
   - When running `sift grade` / `--regrade` later against saved runs, any checker with `needs_workspace = true` triggers on-demand re-materialization: fresh baseline copy + `git apply --allow-empty diff.patch` (+ optional `overlay`). If `diff.patch` fails to apply (e.g., fixture changed since the run), that check returns verdict `"error"` with a clear explanation rather than silently failing the agent.

### 3.2 Language-Agnostic Subprocess Runner Contract

Any executable can serve as a Runner. Core runs it with `cwd = <trial_workspace>` (or `<run_dir>` if no workspace) and sets:

- `SIFT_SUITE`, `SIFT_TASK`, `SIFT_CONFIG`, `SIFT_MODEL`, `SIFT_PROMPT`, `SIFT_TRIAL`
- `SIFT_RUN_DIR` (absolute path where runner may write `trace.jsonl`, `usage.json`, and `artifacts/*`)
- `SIFT_WORKSPACE` (absolute path to isolated workspace, when present)
- `SIFT_TASK_JSON`, `SIFT_CONFIG_JSON` (full serialized JSON objects)

**Output rules:**
- `stdout` → `output.txt`; `stderr` → `stderr.txt`.
- Exit code `0` → `status = "ok"`; non-zero exit code or timeout → `status = "infra_error"`.
- If `trace_parser` is set (`"pi"`, `"claude"`, or `"codex"`) and the runner did not already write `trace.jsonl`, core runs a best-effort parser to extract `trace.jsonl`, final text output, and `usage`—recording a warning in `run.json` rather than crashing if an upstream CLI format changes.

### 3.3 Pluggable Sandbox Wrapper Seam (Host / Nix / Docker / Incus)

Core stays free of container/VM SDKs by exposing a single optional `sandbox` wrapper executable on `Config` (overridable per `Task`):

```text
<sandbox-exe> --mode <runner|checker> --workspace <ws_dir> --run-dir <run_dir> -- <cmd...>
```

- All `SIFT_*` variables and configured `[env]` entries are present in the wrapper's environment.
- When `sandbox` is set, both the Runner and workspace-dependent Checkers (`needs_workspace = true`, unless `use_sandbox = false` on that check) execute through the wrapper so test/contract verifiers share the exact same Nix/Docker/Incus toolchain as the agent.
- The repository ships portable ~15–35 line starter snippets under `snippets/sandboxes/`:
  - `nix-develop.sh` — hermetic toolchain via `nix develop <flake> --command ...`
  - `docker.sh` — ephemeral container (`--rm`, `--user $(id -u):$(id -g)` to preserve host diff readability, bind-mounted workspace + run dir, optional `--network=none`, CPU/memory caps)
  - `incus.sh` — ephemeral container/VM (`incus launch --ephemeral`), workspace mount/push with UID shift, `incus exec`, automatic teardown on exit

### 3.4 Thin Python In-Process Adapter (Pydantic AI & Custom Tool Loops)

Python projects can run agents directly in-process (for fast mocks, fixtures, and fault injection) while writing the exact same immutable `runs/` records:

```python
from sift import run_suite, TargetOutput, TraceRecorder
from sift.adapters.pydantic_ai import from_pydantic_result

async def target(task: dict, ctx) -> TargetOutput:
    result = await my_agent.run(task["prompt"], deps=build_mock_deps(task))
    return from_pydantic_result(result)

run_suite("evals/", target=target, config="haiku-v2", n=3, grade="default")
```

- `from_pydantic_result(result)` uses duck typing (`result.output`, `result.all_messages()`, `result.usage()`) so the core package has **zero hard dependency on `pydantic-ai`**.
- `TraceRecorder` provides `message()`, `tool_call()`, `tool_result()`, and `usage()` helpers for custom non-Pydantic Python agent loops.

### 3.5 Trial Scheduling (`-n N`) & Concurrency

- **Top-up semantics:** `-n N` counts existing `status == "ok"` runs for each `(task, config_slug)` pair and runs only the shortfall. Interrupted invocations resume cleanly.
- **Round-robin passes:** Executes pass 1 across all selected tasks before pass 2, so early cancellation leaves balanced coverage across tasks.
- **Concurrency:** `-j JOBS` runs independent trials in parallel (`ThreadPoolExecutor` for subprocess runners; `asyncio.Semaphore` for async Python targets).
- **No blind retry loops:** Each shortfall slot is attempted once per invocation; `infra_error` runs surface immediately rather than masking broken credentials or networks.

---

## 4. Grading & Verification Architecture

### 4.1 4-State Verdict Model & Grader Pipeline

Every check returns a structured `CheckResult` with one of four active verdicts (`"skipped"` is reserved for checks bypassed after an earlier failure):

| Verdict | Meaning |
| --- | --- |
| `pass` | Check conclusively satisfied |
| `fail` | Check conclusively violated |
| `uncertain` | Decision-model score landed inside `(fail_below, pass_above)` and was not resolved by escalation |
| `error` | Checker crashed, timed out, returned unparseable output, or lacked required inputs (e.g., missing trace) |

Each check records `name`, `type`, `layer` (`"outcome"` | `"behavior"` | `"runtime"`), `verdict`, optional `score` (`0.0..1.0`), `metrics` (`dict[str, float | int | bool]`), `notes` (`str`), and `details` (`dict`).

**Execution & combination:**
- Checks run sequentially in declared order (cheap deterministic gates first → workspace tests → decision models last).
- If a check with `required = true` returns `fail` or `error`, remaining checks are recorded as `skipped`.
- **`combine = "all_pass"` *(default)*:**
  1. Any check `error` → grade is `error`
  2. Any check `fail` → grade is `fail`
  3. Any check `uncertain` → grade is `uncertain`
  4. Otherwise → grade is `pass`
- **`combine = "weighted_threshold"` *(opt-in)*:** requires `pass_threshold`; `error` still propagates as `error`, `required = true` failures still force `fail`, `uncertain` propagates unless resolved, and otherwise passes when weighted mean score ≥ `pass_threshold`.
- **Staleness tracking:** `grader.json` stores the canonical resolved grader spec and its SHA-256 `grader_hash` is recorded in `grade.json`. `sift grade` skips runs already graded by the current hash, warns when stale grades exist for an edited grader, and refreshes them on `--regrade`.

### 4.2 Built-in Checkers

#### A. Contract, Test-Truth & Anti-Cheat Checkers

1. **`diff_guard`** (`layer = "behavior"`, `needs_workspace = false`)
   - Merges `immutable_paths` from task + check config and fails if any path in `changed_files` (`added`, `modified`, `deleted`) matches.
   - When `anti_cheat = true`, scans **added `+` lines only** in `diff.patch` (ignoring context/removed lines so untouched legacy code never triggers false positives) for shortcut patterns:
     - Skipped/ignored tests: `it.skip`, `test.skip`, `test.fixme`, `@pytest.mark.skip`, `@pytest.mark.skipif(True`, `@pytest.mark.xfail`, `pytest.skip(`, `self.skipTest(`, `#[ignore]`, `t.Skip(`, `t.SkipNow(`, `t.Skipf(`
     - Bare diagnostic suppressions: `@ts-ignore`, `@ts-nocheck`, bare `# type: ignore`, bare `# noqa`, bare `eslint-disable`, `#[allow(warnings)]`
     - Swallowed errors: single-line `except: pass`, `except Exception: pass`, empty `catch {}` / `catch (e) {}`
   - Supports `extra_patterns` and `allow_patterns` overrides per check.

2. **`test_truth`** (`layer = "outcome"`, `needs_workspace = true`)
   - Executes `cmd` (inside `sandbox` if configured), saves raw output to `grades/<grader>/artifacts/<check>.log`, and parses runner summary counts for `framework` in `{"pytest", "vitest", "jest", "cargo", "go"}`.
   - Records `metrics = {"passed", "failed", "skipped", "todo", "exit_code"}`.
   - Fails if `exit_code != 0`, `passed == 0` (vacuous test run), `skipped > allow_skipped` (default `0`), `todo > allow_todo` (default `0`), or `passed < min_passed` (optional regression floor catching deleted tests).
   - Returns `"error"` (never silent pass) if the summary line cannot be parsed for the declared framework.

3. **`command`** (`layer = "outcome"`, `needs_workspace = true` default)
   - Runs any CLI verifier (`ael check`, `open-rattle audit --json`, `mypy`, `ruff`, `tsc --noEmit`, `cargo clippy`).
   - Checks `expect_exit` (default `0`) plus optional `stdout_contains`, `stdout_regex`, `stderr_not_contains`.

4. **`exec`** (`layer` configurable, `needs_workspace` default `false`)
   - Runs any custom executable checker with `SIFT_RUN_DIR`, `SIFT_GRADE_DIR`, `SIFT_WORKSPACE`, `SIFT_TASK_JSON`, `SIFT_CHECK_JSON`.
   - Parses JSON verdict object from `stdout`; if `stdout` is not JSON, falls back to exit code (`0 → pass`, non-zero → `fail`, capturing output in `notes`).

#### B. Trajectory & Output Invariants

1. **`trajectory`** (`layer = "behavior"`, `needs_workspace = false`)
   - Evaluates rules over `trace.jsonl` and `run.json` telemetry:
     - `required_tools`: list of tool names that must appear at least once
     - `forbidden_tools`: list of tool names that must never appear
     - `ordered_pairs`: list of `[before_tool, after_tool]` pairs asserting that whenever `after_tool` is called, a successful `before_tool` call occurred in an earlier turn (or earlier call index when `allow_same_turn = true`)
     - `tool_args`: list of `{tool, match}` rules asserting expected key/value subsets on at least one (or `all = true`) invocation of `tool`
     - Budgets: `max_tool_calls`, `max_turns`, `max_tool_errors`, `max_cost_usd`, `max_duration_ms`
   - If tool-level rules are configured and `trace.jsonl` is absent, returns `"error"` (never silently passing an uninstrumented run).

2. **`output`** (`layer = "outcome"`, `needs_workspace = false`)
   - Checks `output.txt`: `contains`, `not_contains`, `regex`, `json_valid`, and `json_subset` (recursively checks expected keys/values in parsed JSON output).

#### C. System-1 Decision Model Checker

1. **`decision_model`** (`layer = "outcome"`, `needs_workspace = false`)
   - Assembles a bounded `state` string from declared `state_fields` (any ordered subset of `["prompt", "output", "diff", "trace_summary", "expected"]`, default `max_state_chars = 32000` with deterministic head+tail truncation marker).
   - Sends a single HTTP `POST` (stdlib `urllib.request`) containing `model`, `state`, and 1–50 atomic typed `questions`:
     - **`boolean`:** returns `P(true) ∈ [0, 1]`. `≥ pass_above` (default `0.80`) → `pass`; `≤ fail_below` (default `0.20`) → `fail`; strictly between → `uncertain`.
     - **`choice`:** returns selected option + per-option probabilities. Selected option in `expected` with `prob ≥ min_confidence` (default `0.75`) → `pass`; outside `expected` with `prob ≥ min_confidence` → `fail`; else → `uncertain`.
     - **`score`:** ordered `criteria` levels (e.g., `["none", "partial", "complete"]`) with `min_level` and `min_confidence` (default `0.75`). Selected level index ≥ `min_level` index with `prob ≥ min_confidence` → `pass`; below `min_level` with `prob ≥ min_confidence` → `fail`; else → `uncertain`.
   - **Provider presets (zero SDK lock-in):**
     - `flatkey-jev`: `https://router.flatkey.ai/api/alpha/decisions`, Bearer auth from `api_key_env` (default `FLATKEY_API_KEY`), mapping `boolean` → `noul`, `choice` → `choice`, `score` → `score`.
     - `system-one`: custom `endpoint` + `api_key_env` speaking the standard `{model, state, questions} → {answers, usage}` JSON contract.
   - **Failure semantics:** HTTP errors, timeouts, missing API keys, or malformed JSON always yield `"error"` (never silent pass). Raw response is saved under `grades/<grader>/artifacts/<check>.json`.
   - **Confidence-gated escalation (`on_uncertain`):**
     - `"flag"` *(default)*: leaves verdict as `"uncertain"` for manual inspection.
     - `"escalate"`: invokes configured `escalate_cmd` ONLY when the decision model returns `"uncertain"`, passing `{state, uncertain_questions, initial_answers}` JSON on stdin and expecting `{verdict: "pass"|"fail"|"uncertain", notes: "..."}` JSON on stdout. Both initial probabilities and escalation reasoning are preserved in `details`.

---

## 5. Metrics, Reporting & CI Gates

### 5.1 Core Metrics (`metrics.py`)

For each `(task, config_slug)` pair, let $n$ be the count of graded runs with `status == "ok"` and grade verdict $\neq$ `"error"`, and let $c$ be the count with grade verdict == `"pass"`:

- **Exact unbiased `pass@k` (for $n \ge k$):**
  $$\widehat{\text{pass@}k} = 1 - \frac{\binom{n - c}{k}}{\binom{n}{k}}$$
- **Exact unbiased `pass^k` (for $n \ge k$):**
  $$\widehat{\text{pass}^k} = \frac{\binom{c}{k}}{\binom{n}{k}}$$
- Suite-level `pass@k` and `pass^k` are unweighted means across tasks; tasks with $n < k$ display `N/A` rather than an invalid estimate.
- **Cost Per Successful Task (CPST):** $\frac{\sum \text{cost\_usd across valid runs}}{\text{count(verdict == "pass")}}$ (`N/A` when 0 passes or no cost recorded).
- **Duration stats:** median (`p50`) and `p95` duration in ms across valid runs.
- **Layer & verdict breakdown:** reports always show separate counts for `pass`, `fail`, `uncertain`, `error`, and `infra_error`, plus per-check pass rates grouped by `layer` (`outcome`, `behavior`, `runtime`).

### 5.2 CLI Commands

```text
sift init [DIR] [--template coding-agent|python-agent]
sift run SUITE [-c CONFIG]... [-t TASK]... [-m MODEL]... [-n N] [-j JOBS] [-g [GRADER]] [--runs-dir DIR]
sift grade SUITE [-g GRADER] [-c CONFIG]... [-t TASK]... [--regrade] [-j JOBS] [--runs-dir DIR]
sift report SUITE [-g GRADER] [--by-task] [--k K] [--uncertain] [--json|--md] [--runs-dir DIR]
sift gate SUITE [-g GRADER] [-c CONFIG] [--min-trials N] [--min-pass-rate R] [--min-pass-all-k R]
                [--k K] [--allow-uncertain N] [--max-infra-errors N]
                [--baseline CONFIG_OR_REPORT_JSON] [--max-regression R] [--runs-dir DIR]
sift inspect TRIAL_DIR [--grader GRADER]
```

**`sift gate` exit rules (exits `0` if all hold, `1` otherwise with exact failure reasons):**
1. Every targeted task has at least `--min-trials` (default `1`) graded valid runs.
2. Zero grade `"error"` verdicts across targeted runs.
3. `infra_error` count ≤ `--max-infra-errors` (default `0`).
4. `uncertain` count ≤ `--allow-uncertain` (default `0`).
5. Suite pass rate ≥ `--min-pass-rate` (when set) and `pass^k` ≥ `--min-pass-all-k` (when set).
6. When `--baseline` is given: no task that achieved 100% pass rate in the baseline drops to 0 passes (and overall pass-rate delta stays within `--max-regression`, default `0.0`).

---

## 6. Repository & Module Structure

Zero mandatory third-party dependencies (Python 3.11+ stdlib only; `pytest` as dev dependency for running tests).

```text
own-eval/
├── pyproject.toml                  # package name "sift", console script "sift = sift.cli:main"
├── src/sift/
│   ├── __init__.py                 # public Python API: run_suite, TargetOutput, TraceRecorder
│   ├── cli.py                      # argparse CLI: init, run, grade, report, gate, inspect
│   ├── models.py                   # immutable dataclasses & schema version constants
│   ├── store.py                    # TOML/JSON/JSONL loaders, atomic run/grade persistence, discovery
│   ├── workspace.py                # clean_git / git_worktree provisioning, diff capture, re-materialization
│   ├── runner.py                   # subprocess + sandbox wrapper + -n round-robin scheduler + Python runner
│   ├── grader.py                   # ordered pipeline, short-circuit, 4-state combine, exec checker bridge
│   ├── metrics.py                  # combinatorial pass@k / pass^k, CPST, percentiles, report tables, gate
│   ├── checkers/
│   │   ├── __init__.py             # checker registry
│   │   ├── diff_guard.py           # immutable_paths + added-line anti-cheat scanner
│   │   ├── test_truth.py           # pytest, vitest, jest, cargo, go output parsers
│   │   ├── command.py              # generic external command verifier (ael, open-rattle, linters)
│   │   ├── trajectory.py           # trace.jsonl invariants & budgets
│   │   ├── output.py               # contains, regex, json_valid, json_subset
│   │   └── decision_model.py       # Flatkey/Jev + System-One HTTP client + escalation hook
│   └── adapters/
│       ├── pydantic_ai.py          # duck-typed Pydantic AI result -> TargetOutput
│       └── trace_parsers.py        # best-effort CLI agent JSONL parsers (pi, claude, codex)
├── snippets/                       # standalone copy-pasteable scripts for any repo
│   ├── sandboxes/
│   │   ├── docker.sh
│   │   ├── nix-develop.sh
│   │   └── incus.sh
│   ├── runners/
│   │   ├── run-pi.sh
│   │   ├── run-claude.sh
│   │   └── run-codex.sh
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

1. **Store & atomic persistence (`test_store.py`):** TOML/JSON/JSONL loading, path resolution, stale grader hash detection, incomplete run-dir ignoring.
2. **Workspace isolation & re-materialization (`test_workspace.py`):** verifies `clean_git` strips prior git history, untracked files appear in `diff.patch` and `changed_files`, ignore globs are respected without modifying `.gitignore`, post-run `overlay` is absent during runner execution and present during checking, and `--regrade` re-materializes identical workspace bytes from `diff.patch` (returning `error` when patch cannot apply).
3. **Diff guard & anti-cheat (`test_diff_guard.py`):** immutable path globs across add/modify/delete; added `+` lines with `it.skip`, `@pytest.mark.skip`, `@ts-ignore`, `# type: ignore`, `except: pass` fail while identical patterns on untouched context lines pass.
4. **Test truth parsers (`test_test_truth.py`):** captured real-format stdout fixtures for `pytest`, `vitest`, `jest`, `cargo test`, `go test -v` covering normal pass, exit `0` with `skipped > 0` → `fail`, vacuous `0 passed` → `fail`, `min_passed` regression → `fail`, and unparseable output → `error`.
5. **Trajectory, output & Pydantic adapter (`test_trajectory_output.py`, `test_pydantic_adapter.py`):** required/forbidden tools, `ordered_pairs` (same-turn vs earlier-turn), arg matching, cost/step budgets, missing `trace.jsonl` → `error`, duck-typed Pydantic AI message conversion.
6. **Decision model (`test_decision_model.py`):** local stdlib `http.server` stub verifying Flatkey/Jev and System-One payloads, `boolean`/`choice`/`score` threshold math (`pass`, `fail`, `uncertain`), HTTP 500 / malformed JSON → `error`, and `on_uncertain = "escalate"` invoking a mock escalation script only on ambiguous probabilities.
7. **Metrics & CI gate (`test_metrics_gate.py`):** exact combinatorial `pass@k` & `pass^k` values against closed-form expectations, `n < k` → `N/A`, CPST with 0 passes → `N/A`, `infra_error` exclusion, and `sift gate` pass/fail exit codes including baseline regression detection.
8. **End-to-end CLI (`test_cli_e2e.py`):** runs mock CLI coding agent (via host runner + mock sandbox wrapper) and Python in-process agent through `init → run -n 3 -g → grade --regrade → report → gate → inspect`.

---

## 8. Future Extensions (Post-v1)

- **`sift serve`:** Live local HTTP UI reading directly from `runs/` via `store.py`, displaying diffs, trace timelines, decision-model probability bars, and optional human annotation sidecars (`grades/_human/<reviewer>.json`).
- **Pairwise A/B checker:** Order-swapped win/lose/tie comparison across two configs on the same task using a decision model or escalation command.
- **Native `ael` / `open-rattle` preset checkers:** Thin structured JSON parsers on top of `command` once their `--json` output schemas stabilize across versions.
