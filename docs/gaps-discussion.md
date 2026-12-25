# Eval gaps discussion

Working notes on what sift still needs before a person can trust an eval that an agent helped write. An outside review named these gaps on 2026-12-25, and each was checked against the code. Most of gap 1 and half of gap 2 are built. The user agreed to the order and to the answers under [Settled](#settled). The details of each design can still change when it is built.

## Order

| # | Gap | What we need | Needs first | Status |
|---|---|---|---|---|
| 1 | Nothing tests the grader itself, apart from a do-nothing trial | [Known runs](#1-known-runs) | | Built, except the second confirmation and three smaller parts |
| 2 | A reviewer and a judge do not see the intent | [Intent where trials are judged](#2-intent-where-trials-are-judged) | | Built for judges, not for reviewers |
| 3 | An agent can propose only a change to one grader file | [Proposals for hidden tests and tasks](#3-proposals-for-hidden-tests-and-tasks) | 1 | Proposed |
| 4 | Nothing says when an eval is good enough to stop | [Stop rule](#4-stop-rule) | 1 | Rule settled in [formalism.md](formalism.md#6-refinement-and-the-loop), batches save what it needs, command proposed |
| 5 | A trial that could reach its hidden tests looks like any other | [Hidden tests without a sandbox](#5-hidden-tests-without-a-sandbox) | | Proposed |
| 6 | A judge's probabilities are not checked | [Judge calibration](#6-judge-calibration) | 1, and labels | Waits for data |
| 7 | `why.md` calls sift one small package | [Wording](#7-wording) | | Proposed |

Gaps 1, 2, 5 and 7 can start in any order. Known runs come first because gaps 3, 4 and 6 use them.

## 1. Known runs

A known run is a saved trial whose right answer is already known. Regrading the known runs after a change to a grader shows whether the grader still gets them right.

**Built.** `sift known add` keeps a saved trial or a patch in `known/`. `sift selfcheck` grades the known runs beside its do-nothing trial and names the tasks for which none has to pass, and `sift validate` checks their files. A proposal says which of them it would turn wrong, and a try grades those that only a command or a model can tell about. The format and its limits are in [reference.md](reference.md#known-runs). Two points differ from the first design:

- There is no `--judges` option. A known run is graded as `sift grade` would, judges included, because a verdict of `pass` cannot be confirmed without them.
- A run made from a patch is graded without `trajectory`, `overlay_guard` and `eval_guard`. It has no steps, so the two guards answer `uncertain` on it, and no such run could be graded a pass.

**Not built.**

- On a proposal's page, the known runs it would turn wrong stand in red in a list of their own, and accepting it takes a second confirmation. Today they are lines among the other signs against the change.
- A proposal's examples become known runs when the person accepts it. They fill in `[checks]` only, because that one check should pass on a trial does not make the whole trial good.
- Sift makes a run that deletes the tests, for each task that has test files or `immutable_paths`.
- A person confirms a suggested run in the UI. Today they remove a line from its `known.toml`.

`sift gate` does not run them. It only reads grades, so CI calls `sift selfcheck` beside it.

## 2. Intent where trials are judged

**Built.** `decision_model` accepts `intent` in `state_fields` and then shows the judge the shared text and the task's own section, before anything else. It is off by default. The text for a task enters the grader hash only where a judge is shown it, so evals that do not use the field keep every grade. See [checkers.md](checkers.md#example-grader-diff_guard--ael--vertex-decision_model).

**Not built.** The trial screen shows that text beside the diff and the review buttons. This needs a drawing first, and it meets the planned work on showing intent on the Eval screen.

**Limit.** The judge gets prose that a person may have left vague. Intent gives the judge context for its questions and does not replace them.

## 3. Proposals for hidden tests and tasks

**Today.** A proposal holds exactly one file, and it has to be a grader the eval already has. A `command` check can carry a short script in `cmd`.

**Proposed.** Let a proposal hold several files that are accepted or rejected together, and add kinds of file one at a time:

| Step | A proposal may also change | What the person sees as evidence |
|---|---|---|
| a | A line of `intent.md`, with the check that enforces it | As now |
| b | Files in a task's `overlay` folder | The new test's answer on the known runs and on saved trials |
| c | A new task | Its do-nothing trial fails and a reference patch passes |
| d | A script for an `exec` check | The answers of the try step |

- A hidden test runs code, so its evidence always comes from the try step, after the person has read the test and allowed it.
- A hidden test that passes the do-nothing run, or fails the known-good one, is refused. This is why known runs come first.
- Only an overlay inside the eval folder can be changed. The example in reference.md keeps it at `../hidden/delete-item`, which stays out of reach, and the refusal has to say so.
- Accepting has to write all the files or none. Today it writes one.
- Step d waits for [#135](https://github.com/NovusEdge/sift-eval/issues/135): an `exec` script does not run inside the Docker, Incus or Daytona wrapper.

## 4. Stop rule

**Today.** `sift report --undecided` lists what no decision covers. Nobody is told when to stop, and the rule exists only in formalism.md.

**Proposed.** `sift report --ready` answers for each task and config, since the rule covers one task and one agent. It says "ready" or names what is missing:

1. The newest finished batch started after the last change to the eval.
2. It has at least `trials` trials.
3. It shows no undecided behaviour and no incomplete record.
4. Its share of unknown verdicts is at most `max_unknown`.
5. Every known run gets an answer it may get.

```toml
# eval.toml
[ready]
trials = 30
max_unknown = 0.1
```

With 30 trials in the first round, at most 12% of further trials would show something undecided, at 95% confidence. The command prints that figure, and says that it does not bound how often a verdict is wrong.

**What has to be recorded first.** Condition 1 needs to know what the eval was when a batch started. A batch now saves that, as [hashes](design.md#batch-progress) of the grader, the decisions and the known runs. Batches from before cannot get them, so `--ready` has to answer "not known" for those. The bound also depends on how many rounds were tried, so each check of a fresh batch has to be counted. That is not built.

## 5. Hidden tests without a sandbox

**Today.** Sift ships Docker, Incus and Daytona wrappers. Without one, the agent runs as the user and can open the overlay folder. `sift run` warns, and `overlay_guard` catches a tool call that names the folder. [design.md](design.md) lists the reads it misses. The warning is gone once the run ends.

**Proposed.**

1. A trial records that its hidden tests were within reach: the task has an overlay and the agent ran outside a sandbox.
2. `sift report` counts such trials beside the pass rate, and the trial screen says so.
3. `sift gate --require-sandbox` fails on them, for a CI that must not depend on the warning being read.

**Open.** A light wrapper that hides only the eval folder would remove the need for an image. Linux, macOS and Windows each need their own mechanism, so the options have to be researched before one is chosen.

**Not proposed.** A longer pattern list for `diff_guard`. A shortcut that got through becomes a known run, and the check that catches it can be an `extra_patterns` entry or a check of its own.

## 6. Judge calibration

**Today.** A judge question passes at a probability of 0.8 or more and fails at 0.2 or less. Nothing checks that answers at 0.8 are right about 80% of the time.

**Why it waits.** The sample evals hold no human review, and none of their graders uses a judge. There is nothing to measure yet.

**Proposed for later.** For each judge question, compare its answers with known runs and human reviews, and print how many of the confident ones were wrong. A label has to be about the question: a review of the whole trial says little about one question of five.

The number of labels needed is small enough to state. If none of 14 confident answers is wrong, the error rate is below 20% at 95% confidence. With 30 it is below 10%.

## 7. Wording

- `why.md` says sift combines its pieces "in one small package". Running, grading and reporting need only the standard library, while the repository also holds a server, an MCP server and a UI. The sentence should claim the first and mention the second.
- The review also said sift does not fit chat, RAG or agents without a workspace. That is the intended scope, and `why.md` already sends prompt and chat evals elsewhere. Nothing to change.

## Settled

The user agreed to these on 2026-12-25:

1. A proposal that breaks a known run is not blocked. The person sees the run in red and confirms a second time, because the known run itself can be wrong. formalism.md rejects such a proposal outright, so sift differs from it here.
2. An agent may suggest a known run, and it counts only after a person confirms it. A label from the agent that also writes the checks proves little.
3. A trial with reachable hidden tests is marked and not refused, with the `sift gate` option for CI. Refusing would break every eval that has hidden tests and no sandbox.
