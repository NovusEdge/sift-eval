# Quickstart

## Install

Requires Python 3.11 or newer. Runtime has zero third-party dependencies.

```bash
uv pip install -e .
# or for development:
uv sync --group dev
```

## 1. Coding Agent Suite (CLI)

Scaffold a suite, run three trials per task with grading enabled, print the report, and check a CI gate:

```bash
sift init my-eval --template coding-agent
sift run my-eval -n 3 -g
sift report my-eval
sift gate my-eval --min-pass-rate 0.80 --min-trials 3
sift inspect my-eval/runs/<suite>/<task>/<config>/<trial_id>
```

Before you spend trials on tasks of your own, run `sift selfcheck my-eval`. It grades a trial in which the agent did nothing and names every task that passes it: such a task's checks hold before any work is done. The scaffold's example task is one, since its only check is `diff_guard`.

The scaffold's agent is `echo`. To run a real one, name it when you scaffold, or add it to an eval you already have. The agents are `claude`, `codex`, `pi` and `opencode`:

```bash
sift init my-eval --agent claude --agent codex   # the first one is the default config
sift runner add pi my-eval
sift run my-eval -c codex -n 3 -g
```

Each agent gets two files that are yours to edit: the runner script `runners/run-<agent>.py`, and `configs/<agent>.toml`, which says what the runner reads and which model names it takes. The agent's own program must be installed and logged in.

To run an agent inside a sandbox, copy one of the wrappers in [`snippets/sandboxes/`](https://github.com/NovusEdge/sift-eval/tree/main/snippets/sandboxes) (Docker, Incus, Daytona, Nix) into the eval and add its path to the config:

```toml
# configs/pi.toml
sandbox = "../sandboxes/docker.py"
```

The runner gets your whole environment. `passthrough_env` names the variables a sandbox wrapper forwards into the sandbox; with `inherit_env = false` the runner itself also gets only `PATH` and those names.

Neither setting keeps your own agent setup out of a trial. Claude Code and Codex read their plugins, skills, hooks and MCP servers from your home folder, so a trial on your machine uses them and the same eval on another machine does not. `agent_settings = "isolated"` makes `run-claude.py` and `run-codex.py` start the program without them; `sift inspect` and `sift report` say which trials ran which way. [Agent settings](design.md#agent-settings) has what is kept out and what is not.

Give the task a starting repo with `workspace`. The scaffold leaves the line commented out. A relative path is resolved from the task file, and `path@ref` takes a git ref of the repo at `path`:

```toml
# tasks/example.toml
name = "example-task"
prompt = """Fix the bug without modifying tests."""
workspace = "../fixtures/example-repo"
immutable_paths = ["tests/**"]
```

`immutable_paths = ["tests/**"]` fails a trial that edits a test. That suits a bug fix. For a task where the agent should add tests, drop the line and put the tests that decide the grade in the task's `overlay` folder, which sift copies in after the agent has exited. [reference.md](reference.md) lists every key of a task, a config and a grader.

## 2. In-Process Python Agent (e.g. Pydantic AI)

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

## Development

```bash
uv run --group dev pytest -v
uv run --group dev ruff check src tests snippets/runners snippets/sandboxes
```
