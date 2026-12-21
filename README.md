# sift (`sift-eval`)

Portable, contract-first evaluation framework for coding agents and Python tool-using agents.

- **Zero runtime dependencies** — Python 3.11+ standard library only.
- **Immutable run artifacts** — every trial writes `run.json`, `diff.patch`, `output.txt`, `trace.jsonl`, and atomic `grades/<grader>/grade.json` so you can regrade offline without re-running agents.
- **Anti-cheat by default** — `diff_guard` catches immutable-path edits and added-line test skips; `test_truth` parses real framework summaries (`pytest`, `vitest`, `jest`, `cargo`, `go`) and fails on vacuous runs or hidden skips.
- **Calibrated decision models** — native support for Vertex AI Decisions (`gemini-decision-2`) and local Ollama/System One (`pplx-decider-flash`) with explicit `pass` / `fail` / `uncertain` / `error` verdicts.
- **Cross-OS portable snippets** — standalone `.py` runners (`pi`, `claude`, `codex`) and sandbox wrappers (`docker`, `incus`, `daytona`, `nix-develop`).

## Install

```bash
uv pip install -e .
# or for development:
uv sync --group dev
```

## Quickstart

### 1. Coding Agent Suite (CLI)

```bash
sift init my-eval --template coding-agent
sift run my-eval -n 3 -g
sift report my-eval
sift gate my-eval --min-pass 0.80 --min-trials 3
sift inspect my-eval/runs/<suite>/<task>/<config>/<trial_id>
```

Point a config at one of the bundled cross-OS Python runners (`snippets/runners/run-{pi,claude,codex}.py`) and optional sandbox wrappers (`snippets/sandboxes/{docker,incus,daytona,nix-develop}.py`):

```toml
# configs/pi.toml
name = "pi"
runner = "../../snippets/runners/run-pi.py"
sandbox = "../../snippets/sandboxes/docker.py"   # optional
trace_parser = "pi"
timeout_secs = 300
passthrough_env = ["HOME", "USER", "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GOOGLE_CLOUD_PROJECT"]
```

### 2. In-Process Python Agent (e.g. Pydantic AI)

```bash
sift init my-py-eval --template python-agent
```

```python
from pathlib import Path
from sift_eval import TargetOutput, TrialContext, run_suite
from sift_eval.adapters.pydantic_ai import from_pydantic_result

async def target(task: dict, ctx: TrialContext) -> TargetOutput:
    result = await my_agent.run(task["prompt"])
    return from_pydantic_result(result)

summary = run_suite(Path("my-py-eval"), target=target, n=3, grade="default")
```

## Built-in Checkers

| Type | Layer | Purpose |
|---|---|---|
| `diff_guard` | behavior | Blocks edits to `immutable_paths` globs and added-line anti-cheat patterns (`it.skip`, `@pytest.mark.skip`, `@ts-ignore`, `# type: ignore`, `except: pass`). |
| `test_truth` | outcome | Runs `pytest` / `vitest` / `jest` / `cargo` / `go`, parses real counts, fails on hidden skips, vacuous `0 passed`, or `< min_passed`. |
| `command` | outcome | Runs any CLI check (`open-rattle`, linters, typecheckers) against the materialized workspace. |
| `ael` | outcome | Runs `ael check --no-daemon --json`, parses structured diagnostics, flags exit `3` (`spec/readonly`) as `.ael/` tamper, and separates tool/setup errors (`2`/`70`/non-JSON) from agent failures. |
| `output` | outcome | Checks `contains`, `not_contains`, regex, `json_valid`, and `json_subset` on `output.txt`. |
| `trajectory` | behavior | Enforces `required_tools`, `forbidden_tools`, `ordered_pairs`, arg matching, and step/cost budgets on `trace.jsonl`. |
| `decision_model` | outcome | Evaluates `boolean`/`noul`, `choice`, and `score` rubrics via Vertex AI (`gemini-decision-2`), Ollama (`pplx-decider-flash`), or generic System One. |
| `exec` | custom | Runs any external executable; reads JSON verdict on stdout or falls back to exit code (`0=pass`, `1=fail`, `2=uncertain`, other=`error`). |

### Example: `ael` + Vertex `decision_model`

```toml
# graders/default.toml
name = "default"

[[checks]]
name = "diff_guard"
type = "diff_guard"
anti_cheat = true
required = true

[[checks]]
name = "arch"
type = "ael"
strict = false
required = true

[[checks]]
name = "quality"
type = "decision_model"
provider = "vertex"          # or "ollama"
project = "my-gcp-project"   # or GOOGLE_CLOUD_PROJECT env var
location = "global"
model = "gemini-decision-2"
fields = ["prompt", "diff", "output"]

[[checks.questions]]
key = "minimal_fix"
type = "boolean"
instructions = "Does the diff fix the bug cleanly without unrelated changes?"
pass_above = 0.8
fail_below = 0.2
```

## Pairwise A/B Comparison & Local Web UI

Compare two configs on the same tasks with order-swapped A/B judging (runs both `A vs B` and `B vs A` to cancel position bias):

```bash
sift compare my-eval --config-a claude --config-b pi --provider vertex --project my-gcp-project
```

Inspect diffs, trace timelines, decision-model probability bars, `--uncertain` queues, and save human review annotations (`grades/_human/<reviewer>.json`) locally:

```bash
sift serve my-eval --port 8765
```

## CLI Reference

- `sift init <dir> [--template coding-agent|python-agent] [--force]`
- `sift run <suite> [-c config ...] [-t task ...] [-m model] [-n N] [-j JOBS] [-g [grader]]`
- `sift grade <suite> [--grader name] [-c config ...] [-t task ...] [--regrade] [-j JOBS]`
- `sift report <suite> [--grader name] [-k K] [--format text|json|markdown]`
- `sift gate <suite> [--grader name] [--min-pass F] [--min-trials N] [--baseline file] [--max-regression F]`
- `sift inspect <trial_dir>`
- `sift compare <suite> --config-a A --config-b B [--provider vertex|ollama|system_one] ...`
- `sift serve <suite> [--host 127.0.0.1] [--port 8765] [--grader name]`

## Development

```bash
uv run --group dev pytest -v
uv run --group dev ruff check src tests snippets/runners snippets/sandboxes
```
