<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/banner-dark.png">
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/banner-light.png">
  <img alt="sift: Freeze agent trials once. Grade and regrade them offline." src="docs/assets/banner-light.png" width="100%">
</picture>

<p align="center">
  <a href="docs/why.md">Why sift</a> &nbsp;·&nbsp;
  <a href="docs/design.md">Design</a> &nbsp;·&nbsp;
  <a href="docs/north-star.md">North star</a> &nbsp;·&nbsp;
  <a href="docs/quickstart.md">Quickstart</a> &nbsp;·&nbsp;
  <a href="docs/checkers.md">Checkers</a> &nbsp;·&nbsp;
  <a href="docs/cli.md">CLI</a>
</p>

<br>

`sift` evaluates coding agents. It runs each trial once, freezes the result on disk, and grades it offline, so you can change what "correct" means and regrade without paying for another agent run.

That separation exists for a larger goal. Evals should be easy to iterate on: a person describes what they want an agent to do, an independent agent shapes an eval from that intent, people review the grades, and the eval improves wherever they disagree. Sift already ships the parts that loop rests on: frozen trials, cheap regrades and checks that are hard to game. The intent and eval-shaping steps are not built yet; [north-star.md](docs/north-star.md) shows which parts exist.

```bash
sift init my-eval --template coding-agent
sift run my-eval -n 3 -g                         # 3 trials per task, graded as they finish
sift grade my-eval --regrade                     # after editing a grader: rescore, no agent runs
sift gate my-eval --min-pass-rate 0.80           # fail CI below an 80% pass rate
sift serve my-eval                               # review uncertain trials in the browser
```

## How it works

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/architecture-dark.png">
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/architecture-light.png">
  <img alt="sift architecture: suite contract to isolated run to frozen trial artifacts to offline short-circuit grading" src="docs/assets/architecture-light.png" width="100%">
</picture>

A trial runs in a fresh copy of the task's starting repo. Sift keeps the agent's output, trace and diff, then deletes the copy. Grading rebuilds the workspace from the same baseline and applies the diff, so a regrade a month later sees the same files the agent left.

Checks run in order and stop at the first required failure, so cheap rules reject a bad diff before a judge model is called. Each grade stores a hash of the grader that produced it, which tells sift when a grade is stale. The reasons behind these choices are in [design.md](docs/design.md).

## Checks that catch gaming

An agent told to make the tests pass can skip them instead. These checks look at what the agent changed and what the test runner reported:

| Checker | Fails the trial when the agent… |
|---|---|
| `diff_guard` | edits protected paths, or adds `@pytest.mark.skip`, `it.skip`, `@ts-ignore`, `except: pass` |
| `test_truth` | hides skips, runs `0 passed`, or passes fewer tests than expected (pytest, vitest, jest, cargo, go) |
| `ael` | tampers with `.ael/` specs |
| `decision_model` | falls below the rubric threshold; borderline scores go to `uncertain` |

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/verdicts-dark.png">
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/verdicts-light.png">
  <img alt="Four-state verdict model: pass, fail, uncertain, and error" src="docs/assets/verdicts-light.png" width="100%">
</picture>

The full checker list is in [checkers.md](docs/checkers.md).

## Runs with

| | |
|---|---|
| Agents | `pi`, `claude`, `codex`, any executable, or an in-process Python target (Pydantic AI adapter included) |
| Sandboxes | local copy-on-write workspace, Docker, Incus, Daytona, Nix |
| Runtime | Python 3.11+, standard library only |
