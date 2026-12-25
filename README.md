<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/banner-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/banner-light.svg">
  <img alt="sift: Iterative evals for coding agents" src="docs/assets/banner-light.svg" width="100%">
</picture>

<br>

Sift evaluates coding agents. It saves each trial to disk and grades it from the saved copy, so you can change a check and regrade without running the agent again.

## Install

You need Python. Any Python 3.8 or newer starts the installer, which gets [uv](https://docs.astral.sh/uv/) if the machine has none and lets uv pick a Python 3.11 or newer for sift itself.

Linux and macOS:

```bash
curl -LsSf https://raw.githubusercontent.com/NovusEdge/sift-eval/main/src/sift_eval/install.py | python3 -I -
```

Windows, in PowerShell:

```powershell
irm https://raw.githubusercontent.com/NovusEdge/sift-eval/main/src/sift_eval/install.py | python -I -
```

This installs the newest build of `main`, with the web UI that `sift serve` shows. The installer asks nothing, and the last line it prints is the path of `sift`. Add `--trajectory` after the `-` for the extra described below, or `--json` for the result as one object. It has been run on Linux and Windows, and not yet on macOS.

`sift update` moves an install to the newest build, `sift update --check` only says whether there is one, and `sift info` shows what is installed. `uv tool uninstall sift-eval` removes it.

To install from source with no script:

```bash
uv tool install "git+https://github.com/NovusEdge/sift-eval"
```

That build has no web UI, so `sift serve` shows its plain built-in page. It installs `rich` and `rich-argparse` for coloured tables and a progress bar in the terminal, and `fastapi` and `uvicorn` for `sift serve`. To run, grade and report, sift needs only the standard library, so a minimal install can leave all four out. It then prints plain text and has no `sift serve`:

```bash
uv pip install --no-deps "git+https://github.com/NovusEdge/sift-eval"
```

The `trajectory` extra, on Python 3.12 or later, also saves each Claude Code, Codex, pi or opencode trial as an [ATIF](https://github.com/harbor-framework/atif) trajectory file: the session id, the model, token counts, every step, and each subagent on its own. Install it with `uv tool install "sift-eval[trajectory] @ git+https://github.com/NovusEdge/sift-eval"`.

## Quickstart

The scaffolded suite uses `echo` as its agent, so these commands work before you connect a real one.

```console
$ sift init my-eval --template coding-agent
$ sift run my-eval -n 3 -g
executed=3 ok=3 agent_error=0 infra_error=0 graded=3
$ sift report my-eval
Suite: my-eval | Grader: default | k=1
Note: 3 run(s) have no recorded steps (no trace.jsonl)
Note: default reported a cost for 0 of 3 run(s), so its CPST is N/A
Note: every graded trial passed, so these tasks separate nothing

Config   Suite Pass  Pooled  95% CI       Range   pass@1  pass^1  P/F/U/E  AgentErr  InfraErr  CPST  p50ms
-------  ----------  ------  -----------  ------  ------  ------  -------  --------  --------  ----  -----
default  100.0%      100.0%  29.2-100.0%  100.0%  100.0%  100.0%  3/0/0/0  0         0         N/A   8
```

`-n 3` runs three trials per task and `-g` grades each one as it finishes. `P/F/U/E` counts the trials graded pass, fail, uncertain and error. `95% CI` is the exact interval for the pooled pass rate, wide here because there are only three trials. With two or more configs, a line per pair says whether the trials can [tell them apart](docs/design.md#intervals-and-comparisons). `Range` is where the pass rate lies once the trials no check could settle are counted both ways; it is one figure when every trial is settled. The first two notes come from the scaffold's runner, `echo`, which takes no steps and reports no cost. The third says that a task every trial passes cannot show a difference between configs.

Now change what counts as correct. Add a check to `my-eval/graders/default.toml`:

```toml
[[checks]]
name = "says_fixed"
type = "output"
contains = ["fixed"]
```

The saved grades came from the old grader. Sift reports them as stale, and `--regrade` rescores the three saved trials:

```console
$ sift grade my-eval
Warning: 3 stale grade(s) detected; pass --regrade to refresh.
graded=0 current=0 stale=3 infra_skipped=0
$ sift grade my-eval --regrade
graded=3 current=0 stale=0 infra_skipped=0
$ sift gate my-eval --min-pass-rate 0.8
GATE FAIL (default):
  - suite_pass_rate=0.0% < min_pass_rate=80.0%
$ sift inspect my-eval/runs/my-eval/example-task/default/20261223T142915Z-611646
Trial: 20261223T142915Z-611646
Suite/Task/Config: my-eval / example-task / default (model=anthropic/claude-sonnet-5-5)
Status: ok (exit=0, timed_out=False, duration=2ms)

Grade (default): fail (hash=8391cbb4c60b)
  - [pass] diff_guard (diff_guard/behavior) score=1.00: diff clean
  - [fail] says_fixed (output/outcome) score=0.00: output missing 'fixed'
```

The agent did not run again. `sift gate` exits 1, so it can fail a CI job.

To evaluate a real agent, write its runner and config with `sift runner add claude my-eval` (or `codex`, `pi`, `opencode`), give the task a `workspace`, and run with `-c claude`. [quickstart.md](docs/quickstart.md) has both, and [reference.md](docs/reference.md) lists every key of each file.

## Agent guide

Tell the agent to run `sift guide`. It prints, for the installed version, the order of work, the exit codes, and what has to hold before a pass rate is worth reporting. `sift init` leaves the same text in the new eval folder as `AGENTS.md`.

## Trial files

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

The agent works in a fresh copy of the task's starting repo, and sift deletes the copy after saving the diff. To grade, sift copies the starting repo again, confirms its hash, applies the diff and then adds the task's hidden tests. A regrade a month later sees the same files the first grade saw. The hidden tests are never in the agent's workspace. They are out of its reach only when the config has a sandbox: without one the agent runs as you and can open the folder they are kept in, and `sift run` says so.

## Verdicts

| Verdict | Meaning |
|---|---|
| `pass` | Every check passed |
| `fail` | At least one check failed |
| `uncertain` | Nothing failed, but a judge model was not sure. The trial goes to a person |
| `error` | A check crashed or could not read its input. The grader is broken, not the agent |

A run that times out counts as a failure. A run that dies for a reason outside the agent, such as a missing API key or a rate limit, is reported separately and left out of the pass rate. Sift learns the reason from the runner's exit code: the bundled runners exit with 75 for these failures, and a runner of your own has to do the same or the trial is graded `fail`.

## Checks

A grader is an ordered list of checks. A failed check marked `required` skips the ones after it, so a diff that deletes the tests never reaches a judge model.

| Check | Looks at | Fails when |
|---|---|---|
| `diff_guard` | the diff | protected paths were edited, or a line such as `@pytest.mark.skip`, `@ts-ignore` or `except: pass` was added |
| `test_truth` | the test runner's summary (pytest, vitest, jest, cargo, go) | tests were skipped, `0 passed`, or fewer passed than required |
| `own_tests` | the agent's own tests, run without its change and with it | the agent wrote none, they pass without the change, or they fail with it |
| `trajectory` | the trace | a forbidden tool was called, a required one was not, or a step or cost budget was exceeded |
| `overlay_guard` | the trace | a tool call names the folder of the task's hidden tests |
| `eval_guard` | the trace | a tool call names the eval folder, outside the trial's own workspace and trial folder |
| `command` | the rebuilt workspace | a linter, type checker or other command fails |
| `ael` | the rebuilt workspace | `ael check` reports a diagnostic, or `.ael/` was changed |
| `output` | `output.txt` | text, a regex or a JSON shape does not match |
| `decision_model` | a judge model's probabilities | the probability is at or below `fail_below`. Between `fail_below` and `pass_above` the check is `uncertain` |
| `exec` | anything | your own script says so |

`diff_guard` matches a fixed list of patterns, so a shortcut that is not on the list passes. [checkers.md](docs/checkers.md) has the options for each check.

## Agents and sandboxes

- **Agents:** `pi`, `claude`, `codex`, `opencode` (run only against a stand-in model provider so far), any executable, or a Python function called in-process (a Pydantic AI adapter is included).
- **Sandboxes:** a local copy of the workspace, Docker, Incus, Daytona or Nix.

Runners and sandboxes are single scripts that you edit. `sift init --agent` and `sift runner add` copy a runner into your eval; sandbox wrappers are in `snippets/sandboxes/`.

Without a sandbox the agent program starts as it does when you run it yourself, so your own plugins, skills, hooks and MCP servers take part in every trial. `agent_settings = "isolated"` in a config makes the Claude Code and Codex runners start it without them. Each trial records which of the two it was. See [Agent settings](docs/design.md#agent-settings).

## Human review

- `sift serve my-eval` opens a local page with each trial's diff, trace and grade, and a queue of the `uncertain` trials for a person to review. Given a folder of evals, the web UI lists them and switches between them, and each one's trials are served as JSON under `/api/evals/<name>/`.
- `sift report my-eval --disagreements` lists the trials where a reviewer and the grader gave different verdicts.

Reviews do not change grades or pass rates. They show which check to fix.

## Roadmap

The goal is an eval that improves in rounds: a person writes down what they want from the agent, a second agent drafts the eval, people review the grades, and the eval is revised wherever they disagree. Sift has the parts that make a round cheap, which are saved trials, regrading and the disagreement report. A person still revises the eval by hand. What they want goes in the eval's `intent.md`. The agent that drafts evals from it is not built.

- [north-star.md](docs/north-star.md) lists each step and whether it exists.
- [formalism.md](docs/formalism.md) works out the model behind it: outcomes, verdicts that can say "cannot tell", and when to stop revising.

## Documentation

- [Why sift](docs/why.md): the problems it addresses, other tools, and when to use one of them instead
- [Design](docs/design.md): the reason for each decision
- [CLI](docs/cli.md): every command and what `sift gate` checks
- [HTTP API](docs/api.md): the routes of `sift serve`
- [File reference](docs/reference.md): every key of `eval.toml`, a task, a config and a grader, and the format of `intent.md`
