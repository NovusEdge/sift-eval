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

Evaluating coding agents usually breaks down in three ways: every change to a rubric forces another expensive agent run, agents game weak checks by skipping tests or editing specs, and flaky infrastructure gets mixed in with real model failures.

`sift` splits execution from evaluation. Each trial runs once in an isolated git workspace and freezes its artifacts on disk (`run.json`, `diff.patch`, `output.txt`, `trace.jsonl`). From there, you can write stricter checks, swap decision models, or compare two agents head-to-head without ever running the agent again.

## How it works

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/architecture-dark.png">
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/architecture-light.png">
  <img alt="sift architecture: suite contract to isolated run to frozen trial artifacts to offline short-circuit grading" src="docs/assets/architecture-light.png" width="100%">
</picture>

Suites live as plain TOML and JSONL files in git. When you run a suite, `sift` gives each trial a clean copy-on-write git workspace (locally or inside Docker, Incus, Daytona, or Nix), executes either a CLI coding agent or an in-process Python target, and writes the resulting diff, output, and tool trace into an immutable trial directory.

Grading runs offline against those frozen artifacts. Checks execute in order and short-circuit on required failures, so cheap deterministic rules filter out bad diffs before a decision model ever runs. Every grade is written as an atomic sidecar (`grades/<grader>/grade.json`) tagged with a SHA-256 hash of the grader config, so `sift` always knows when a grade is stale.

## Built for skeptical grading

Agents are resourceful at making exit codes green without solving the problem. `sift` assumes you want to catch that by default:

- **Diff and spec integrity.** `diff_guard` rejects edits to protected paths and added-line shortcuts like `@pytest.mark.skip`, `it.skip`, `@ts-ignore`, `# type: ignore`, or `except: pass`. For repos using `ael`, the built-in `ael` checker flags `.ael/` spec tampering separately from ordinary lint failures.
- **Real test counts.** `test_truth` parses actual runner output (`pytest`, `vitest`, `jest`, `cargo`, `go`) and fails on hidden skips, vacuous `0 passed` runs, or fewer passing tests than expected.
- **Four-state verdicts.** Instead of forcing a judge to guess pass or fail on borderline diffs, `sift` keeps four distinct states:

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/verdicts-dark.png">
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/verdicts-light.png">
  <img alt="Four-state verdict model: pass, fail, uncertain, and error" src="docs/assets/verdicts-light.png" width="100%">
</picture>

Borderline trials land in an `uncertain` queue that you can review in the local web UI (`sift serve`) with colored diffs, tool-call timelines, and decision-model probability bars. When comparing two models or prompts directly, `sift compare` runs order-swapped A/B judging (`A vs B` and `B vs A`) to cancel out position bias.

## Portable by design

The core package (`sift-eval`) uses only the Python 3.11+ standard library with zero runtime dependencies. It works with CLI coding agents (`pi`, `claude`, `codex`, or any executable) and in-process Python agents (including a duck-typed Pydantic AI adapter), and ships standalone Python snippets for local and cloud sandboxes.

## Documentation

| Guide | What's inside |
|---|---|
| [Quickstart](docs/quickstart.md) | Installation, CLI coding-agent setup, in-process Python target, and sandbox configs |
| [Checkers &amp; A/B](docs/checkers.md) | Built-in checker catalog, `ael` + Vertex/Ollama `decision_model` example, A/B compare, and `sift serve` |
| [CLI Reference](docs/cli.md) | All `sift` subcommands and flags |
| [Changelog](CHANGELOG.md) | Release history |
