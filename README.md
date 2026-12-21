<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/banner-dark.png">
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/banner-light.png">
  <img alt="sift — Freeze agent trials once. Grade and regrade them offline." src="docs/assets/banner-light.png" width="100%">
</picture>

<p align="center">
  <a href="docs/quickstart.md">Quickstart</a> &nbsp;·&nbsp;
  <a href="docs/checkers.md">Checkers &amp; A/B</a> &nbsp;·&nbsp;
  <a href="docs/cli.md">CLI Reference</a> &nbsp;·&nbsp;
  <a href="CHANGELOG.md">Changelog</a>
</p>

<br>

`sift` runs each coding-agent trial once, freezes the result on disk, and grades it offline. Change a rubric or swap the judge model, then regrade without paying for another agent run.

```bash
sift init my-eval --template coding-agent
sift run my-eval -n 3 -g                       # 3 trials per task, graded
sift gate my-eval --min-pass 0.80              # CI gate
sift serve my-eval                             # review uncertain trials in the browser
```

## How it works

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/architecture-dark.png">
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/architecture-light.png">
  <img alt="sift architecture: suite contract to isolated run to frozen trial artifacts to offline short-circuit grading" src="docs/assets/architecture-light.png" width="100%">
</picture>

Checks run in order and stop at the first required failure, so cheap rules reject a bad diff before a judge model runs. Each grade records a hash of its grader config, which tells `sift` when a grade is stale.

## Checks that catch gaming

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

## Runs with

| | |
|---|---|
| Agents | `pi`, `claude`, `codex`, any executable, or an in-process Python target (Pydantic AI adapter included) |
| Sandboxes | local copy-on-write workspace, Docker, Incus, Daytona, Nix |
| Runtime | Python 3.11+, standard library only |
