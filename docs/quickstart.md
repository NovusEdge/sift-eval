# Quickstart

The [README](../README.md#quickstart) installs sift and runs the scaffolded eval, whose agent is `echo`. This page takes that eval to a real agent.

## From the web UI

Start `sift serve` on a folder that holds evals, empty or not, and press "New eval". It asks for a name, a template and an agent, and writes what `sift init` writes into a new folder there. It never writes over an existing one. A server started on a single eval has no such button.

The open-folder button in the form ("Another folder") takes a path the server does not serve yet. sift [remembers it](cli.md#remembered-folders) and serves it every time from then on, so the evals of several projects open together. `sift folders add PATH` does the same from the terminal.

## Selfcheck

Before you spend trials on tasks of your own, run `sift selfcheck my-eval`. It grades a trial in which the agent did nothing and names every task that passes it: such a task's checks hold before any work is done. The scaffold's example task is one, since its only check is `diff_guard`. It also grades the eval's [known runs](reference.md#known-runs). Add a correct solution for each task with `sift known add`, or a grader that fails everything will look right.

## Changing a check and regrading

After you change a grader, saved grades are stale. `sift grade` reports them, and `--regrade` rescores the same saved trials without starting the agent again:

```console
$ sift grade my-eval
Warning: 3 stale grade(s) detected; pass --regrade to refresh.
graded=0 current=0 stale=3 infra_skipped=0
$ sift grade my-eval --regrade
graded=3 current=0 stale=0 infra_skipped=0
```

`sift inspect <trial_dir>` prints one trial's grade and the answer of each check. `sift gate my-eval --min-pass-rate 0.8` turns the result into a CI exit code, and exits 1 when the threshold is missed.

## Agents

Name the agent when you scaffold, or add it to an eval you already have. The agents are `claude`, `codex`, `pi` and `opencode`:

```bash
sift init my-eval --agent claude --agent codex   # the first one is the default config
sift runner add pi my-eval
sift run my-eval -c codex -n 3 -g
```

Each agent gets two files that are yours to edit: the runner script `runners/run-<agent>.py`, and `configs/<agent>.toml`, which says what the runner reads and which model names it takes. The agent's own program must be installed and logged in.

## Sandboxes

To run an agent inside a sandbox, copy one of the wrappers in [`snippets/sandboxes/`](https://github.com/NovusEdge/sift-eval/tree/main/snippets/sandboxes) (Docker, Incus, Daytona, Nix) into the eval and add its path to the config:

```toml
# configs/pi.toml
sandbox = "../sandboxes/docker.py"
```

The runner gets your whole environment. `passthrough_env` names the variables a sandbox wrapper forwards into the sandbox. With `inherit_env = false` the runner itself also gets only `PATH` and those names.

Neither setting keeps your own agent setup out of a trial. Claude Code, Codex and opencode read their plugins, skills, hooks and MCP servers from your home folder, so a trial on your machine uses them and the same eval on another machine does not. `agent_settings = "isolated"` makes `run-claude.py`, `run-codex.py` and `run-opencode.py` start the program without them. `sift inspect` and `sift report` say which trials ran which way. [Agent settings](design.md#agent-settings) has what is kept out and what is not.

## Workspace

Give the task a starting repo with `workspace`. The scaffold leaves the line commented out. A relative path is resolved from the task file, and `path@ref` takes a git ref of the repo at `path`:

```toml
# tasks/example.toml
name = "example-task"
prompt = """Fix the bug without modifying tests."""
workspace = "../fixtures/example-repo"
immutable_paths = ["tests/**"]
```

`immutable_paths = ["tests/**"]` fails a trial that edits a test. That suits a bug fix. For a task where the agent should add tests, drop the line and put the tests that decide the grade in the task's `overlay` folder, which sift copies in after the agent has exited. [reference.md](reference.md) lists every key of a task, a config and a grader.

## Python target

An agent that is a Python function runs in-process, with no runner script. A Pydantic AI adapter is included:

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

From a clone of the repository:

```bash
uv sync --group dev
uv run --group dev pytest -v
uv run --group dev ruff check src tests snippets/runners snippets/sandboxes
```
