<picture>
  <source media="(prefers-reduced-motion: reduce) and (prefers-color-scheme: dark)" srcset="docs/assets/banner-dark-still.webp">
  <source media="(prefers-reduced-motion: reduce)" srcset="docs/assets/banner-light-still.webp">
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/banner-dark.webp">
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/banner-light.webp">
  <img alt="sift: Iterative evals for coding agents" src="docs/assets/banner-light.webp" width="100%">
</picture>

Sift evaluates coding agents. Each trial is saved to disk and graded from the saved copy, so you can change a check and regrade without running the agent again.

[Install](#install) · [Try it](#try-it) · [Run a real agent](#run-a-real-agent) · [Docs](#docs)

## Install

You need Python. The installer works with Python 3.8 or newer, gets [uv](https://docs.astral.sh/uv/) if the machine has none, and lets uv pick Python 3.11 or newer for sift.

Linux and macOS:

```bash
curl -LsSf https://raw.githubusercontent.com/NovusEdge/sift-eval/main/src/sift_eval/install.py | python3 -I -
```

Windows, in PowerShell:

```powershell
irm https://raw.githubusercontent.com/NovusEdge/sift-eval/main/src/sift_eval/install.py | python -I -
```

The installer asks nothing, and the last line it prints is the path of `sift`. For source installs, the `trajectory` extra, `sift update` and uninstall, see [the installed sift](docs/cli.md#the-installed-sift).

## Try it

The scaffolded eval uses `echo` as its agent, so these commands work before you connect a real one.

```console
$ sift init my-eval --template coding-agent
$ sift run my-eval -n 3 -g
executed=3 ok=3 agent_error=0 infra_error=0 graded=3 batch=20261225T142746Z-979b85
$ sift report my-eval
Suite: my-eval | Grader: default | k=1
Note: 3 run(s) have no recorded steps (no trace.jsonl)
Note: default has a cost for 0 of 3 run(s), so its CPST is N/A
Note: every graded trial passed, so these tasks separate nothing

Config   Suite Pass  Pooled  95% CI       Range   pass@1  pass^1  P/F/U/E  AgentErr  InfraErr  CPST  p50ms
-------  ----------  ------  -----------  ------  ------  ------  -------  --------  --------  ----  -----
default  100.0%      100.0%  29.2-100.0%  100.0%  100.0%  100.0%  3/0/0/0  0         0         N/A   3
```

`95% CI` is the exact interval for the pooled pass rate, and `Range` is where the pass rate lies when trials no check could settle are counted both ways. [quickstart.md](docs/quickstart.md) explains the other columns, and how to change a check and regrade the saved trials.

## Run a real agent

```bash
sift init my-agent-eval --agent claude
sift run my-agent-eval -c claude -n 3 -g
```

`--agent` accepts `claude`, `codex`, `pi` and `opencode`. Give the task a `workspace`, and see [quickstart.md](docs/quickstart.md#agents) for runners, sandboxes and `sift selfcheck`.

## How it works

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/loop-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/loop-light.svg">
  <img alt="One trial in sift: sift run starts the agent and saves run.json, output.txt, diff.patch and trace.jsonl to disk. sift grade checks the saved trial and passes it. After hidden tests are added, sift grade --regrade checks the same files again and fails it, without running the agent." src="docs/assets/loop-light.svg" width="100%">
</picture>

Grading never starts the agent. It rebuilds the task's workspace from the verified baseline, applies the saved diff, adds the task's hidden tests and runs the grader, so a regrade a month later sees the same files as the first grade.

<details>
<summary>Trial folder</summary>

```text
runs/<suite>/<task>/<config>/<trial_id>/
  run.json                        status, exit code, duration, hash of the starting files
  output.txt                      what the agent printed
  diff.patch                      what it changed in the task's workspace
  trace.jsonl                     its tool calls, when the runner records them
  trajectory.atif.jsonl           its session, models and steps, with the `trajectory` extra
  grades/<grader>/grade.json      verdict, each check's result, hash of the grader
  grades/_human/<reviewer>.json   a review saved from `sift serve`
```

</details>

## Agent access

`sift mcp` gives your own coding agent tools to read an eval's results and propose a change to a grader:

```bash
sift folders add /path/to/evals
claude mcp add --scope user sift -- sift mcp
codex mcp add sift -- sift mcp
opencode mcp add sift -- sift mcp
```

You read each proposal in `sift serve`: the reason, the diff, and what the new check answers on saved trials. You accept it, reject it, or send it back with a comment. After you accept, the agent regrades the saved trials.

<img alt="A proposal in sift serve. On the left, the sentence it is for, the agent's reason and the comments, with one the agent resolved in revision 2. On the right, five example trials with the expected answer and the check's answer, all right." src="docs/assets/proposal.webp" width="100%">

See [Connecting an agent](docs/cli.md#connecting-an-agent) for the tools and what they cannot do.

## What you get

| Feature | What it does |
|---|---|
| **Saved trials and regrading** | Every trial stays on disk. Change a check or add a hidden test, then run `sift grade --regrade` without calling the agent again. [design.md](docs/design.md) |
| **Hidden tests** | A task's `overlay` files enter the workspace only after the agent exits. [reference.md](docs/reference.md) |
| **Checks that resist gaming** | `diff_guard`, `test_truth`, `own_tests`, `trajectory`, `overlay_guard`, `eval_guard` and more. [checkers.md](docs/checkers.md) |
| **A judge that can be unsure** | `decision_model` returns `pass`, `fail` or `uncertain`; an unsure answer goes to review instead of rounding to a pass or fail. [design.md](docs/design.md#a-judge-can-say-it-is-unsure) |
| **CI and review** | `sift gate` for pass-rate thresholds and regressions; `sift serve` for diffs, traces, proposals and the uncertain queue. [cli.md](docs/cli.md), [api.md](docs/api.md) |

## Docs

- Start here: [quickstart.md](docs/quickstart.md) · [reference.md](docs/reference.md)
- How it works: [why.md](docs/why.md) · [design.md](docs/design.md) · [formalism.md](docs/formalism.md) · [north-star.md](docs/north-star.md)
- Interfaces: [cli.md](docs/cli.md) · [api.md](docs/api.md) · [checkers.md](docs/checkers.md)
