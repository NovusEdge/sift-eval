# Why sift?

I think evals will get much easier once they can be built iteratively. Start from a known state, describe the intent (what you want the agent to do), and let an independent agent shape an eval from that description. Then let human feedback correct the eval wherever it judged wrong. I also think the tool that does this has to be simple and hackable, because every repo's idea of "the agent did the right thing" is different.

Sift does not do all of that yet. [north-star.md](north-star.md) separates what ships from what is proposed. This page explains why the parts that do ship look the way they do.

## What makes an eval hard to iterate on

An eval for a coding agent has two halves: the agent's attempt, and the judgement of that attempt. Iterating means changing the judgement many times. A few things make each of those changes expensive or untrustworthy.

**Every change re-runs the agent.** If grading happens inside the run, fixing a rubric or adding a test means paying for every agent trial again, and waiting for it. Sift writes each trial to disk once and grades it separately, so `sift grade --regrade` rescores old trials with no agent calls.

**Old grades look current.** Once grading is separate, a grade can outlive the grader that produced it. Sift hashes the grader spec, any checker scripts and the task's hidden test files into each grade, and `sift gate` refuses stale grades by default.

**The agent can satisfy the check instead of the intent.** Asked to make tests pass, an agent can skip them, delete them or catch the exception. A judge reading the agent's summary may not notice. Sift's deterministic checks read the diff and the test runner's own output, and hidden tests are copied in only after the agent exits.

**A judge's doubt gets rounded off.** When a judge model is 55% sure, a pass/fail threshold turns that into a confident verdict either way. Sift keeps it as `uncertain` and sends it to a person, which is also where the human feedback in the loop starts.

**A timeout is quietly dropped.** If a run that hit the time limit leaves the denominator, an agent that gives up on hard tasks scores better. Sift counts it as a failure and separates out only the failures that are the harness's fault.

The reasoning for each is in [design.md](design.md).

## Why not an existing framework?

Several tools cover part of this. The table reflects each project's public documentation as of December 2026; "not documented" means the docs I checked do not describe the feature, not that it is impossible.

| | Regrade saved outputs without re-running | Run a CLI coding agent and grade its changes | Judge can return "unsure" |
|---|---|---|---|
| [Inspect AI](https://inspect.aisi.org.uk/scoring-workflow.html) | Yes, `inspect score` on a log | Partly: sandboxes and Agent Bridge run Claude Code or Codex; diff grading is up to your scorer | No (correct, incorrect, partial credit) |
| [Promptfoo](https://www.promptfoo.dev/docs/guides/evaluate-coding-agents/) | Not documented as a CLI feature | Yes: agent SDK providers, a fresh working copy per call and a `workspaceDiff` | No |
| [DeepEval](https://deepeval.com/docs/evaluation-flags-and-configs) | Not documented; cached results are reused only when metrics are unchanged | Not documented | No |
| [Pydantic Evals](https://pydantic.dev/docs/ai/evals/evals/) | Not documented | Not documented; tasks are in-process functions | Not documented |
| [smevals](https://simonwillison.net/2026/Jul/31/smevals/) | Runs and grading are stored separately | Not documented | Not documented |

If you already use Inspect, its `inspect score` covers offline rescoring, and its sandbox ecosystem is larger than sift's. If you want a coding agent graded against a workspace diff inside a broader prompt-testing setup, Promptfoo does that. smevals is closest to sift in spirit: runs on disk, executable checks, grading as its own step.

Sift exists because I wanted the combination in one small package: a workspace rebuilt from a verified baseline on every grade, staleness tracking, hidden tests, anti-gaming checks and an `uncertain` verdict, with nothing beyond the Python standard library needed to run, grade and report. Runners and sandboxes are standalone scripts in `snippets/` that you copy and edit rather than plugins you configure. That is what I mean by hackable, and it is also what the eval-shaping agent in the north star will need: a format simple enough that another agent can write graders and tests for it.

## When sift is the wrong tool

- You evaluate prompts or chat responses with no files or workspace involved. A prompt-testing framework will need less setup.
- You need a large library of ready-made benchmarks. Sift ships two starter templates, not benchmark suites.
- You want a hosted dashboard or team-wide result storage. Sift writes JSON to a local `runs/` directory and serves a local web UI.

## What sift does not promise

The anti-gaming checks match known patterns. `diff_guard` looks for a fixed list of added lines such as `@pytest.mark.skip` and `@ts-ignore`; a shortcut not on the list passes. `test_truth` trusts the test runner's summary line.

The `uncertain` band is only as calibrated as the judge model's probabilities. Sift reads them but does not check them.

Human reviews saved by `sift serve` do not affect grades, pass rates or gates. `sift report --disagreements` shows where they differ from the grades, and revising the eval is still up to a person. The [north star](north-star.md) describes how that could change.
