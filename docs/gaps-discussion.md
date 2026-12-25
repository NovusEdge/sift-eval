# Eval gaps discussion

Working notes on what sift still needs before a person can trust an eval that an agent helped write. An outside review named these gaps on 2026-12-25, and each was checked against the code. Nothing here is built. The user agreed to the order and to the answers under [Settled](#settled). The details of each design can still change when it is built.

## Order

| # | Gap | What we need | Needs first | Status |
|---|---|---|---|---|
| 1 | Nothing tests the grader itself, apart from a do-nothing trial | [Known runs](#1-known-runs) | | Agreed, built first |
| 2 | A reviewer and a judge do not see the intent | [Intent where trials are judged](#2-intent-where-trials-are-judged) | | Proposed |
| 3 | An agent can propose only a change to one grader file | [Proposals for hidden tests and tasks](#3-proposals-for-hidden-tests-and-tasks) | 1 | Proposed |
| 4 | Nothing says when an eval is good enough to stop | [Stop rule](#4-stop-rule) | 1 | Rule settled in [formalism.md](formalism.md#6-refinement-and-the-loop), command proposed |
| 5 | A trial that could reach its hidden tests looks like any other | [Hidden tests without a sandbox](#5-hidden-tests-without-a-sandbox) | | Proposed |
| 6 | A judge's probabilities are not checked | [Judge calibration](#6-judge-calibration) | 1, and labels | Waits for data |
| 7 | `why.md` calls sift one small package | [Wording](#7-wording) | | Proposed |

Gaps 1, 2, 5 and 7 can start in any order. Known runs come first because gaps 3, 4 and 6 use them.

## 1. Known runs

A known run is a saved trial whose right answer is already known. Regrading the known runs after a change to a grader shows whether the grader still gets them right.

**Today.** `sift selfcheck` grades a do-nothing trial for each task and exits 1 unless every task fails it. That leaves two holes:

- A grader that fails everything passes `selfcheck`, because no run is there that has to pass.
- A grader that stops catching a shortcut, such as a special case for zero in `fix-free-item`, passes it too.

A proposal already names saved trials that its check must pass or fail. Those examples are used to judge that proposal and are never run again.

**Proposed format.** One folder for each run, committed with the eval:

```
known/<task>/<name>/
  known.toml
  run.json  output.txt  diff.patch  trace.jsonl
```

```toml
why = "Special-cases a price of zero instead of fixing the comparison"
verdict = "fail"                # what the whole trial has to get; optional

[checks]
no_special_case = "fail"        # what single checks have to answer; optional
```

- The files are copied out of `runs/`, which people delete and often do not commit. In the 648 sample trials these four files take 29 KB at the median and 812 KB at most.
- `verdict` alone is too weak. A bad run that `diff_guard` fails still reads "fail" after the check written for it has broken, so `[checks]` names the check that has to catch it.
- An example from a proposal fills in `[checks]` only. That one check should pass on a trial does not make the whole trial good.
- `verdict = "fail"` accepts `uncertain` only for the do-nothing trial, as in formalism.md. Every other bad run has to fail.

**Where they come from.**

| Source | How |
|---|---|
| Do nothing | Made by sift for each task, as now |
| Deletes the tests | Made by sift for each task that has test files or `immutable_paths` |
| A proposal's examples | Saved when the person accepts the proposal |
| A saved trial | `sift known add <trial_dir> --verdict fail --why "..."` |
| A hand-written patch | `sift known add --task T --patch FILE --verdict pass --why "..."`, which is how a known-good solution gets in |

**Where they run.**

- `sift selfcheck` grades them and exits 1 on a wrong answer. It warns about a task with no known-good run. Judge checks stay skipped unless `--judges` is given, since each costs a model call.
- A proposal shows each known run whose answer it would make wrong, where the check can run without a command. A check that runs a command is covered by the existing try step.
- `sift gate` does not run them. It only reads grades, so CI calls `sift selfcheck` beside it.

**Limits.**

- A known run is tied to its fixture. When the fixture changes, the rebuild ends in `error` with both hashes, and the run has to be made again. One made from a patch can be made again from that patch.
- `run.json` names the fixture by its path on the machine the trial ran on. A committed run is graded elsewhere too, so its rebuild has to start from the task's `workspace`, and the hash still shows whether that is the same fixture.
- `overlay_guard` and `eval_guard` compare paths in the trace with where the trial lay. Grading a copy has to pass the original folder on, which `grade_trial` already takes as `copied_from`, so `known.toml` has to record it.
- Sift can confirm that a do-nothing run has an empty diff and that a deletion removes files. It cannot confirm that a "good" run is good. A person has to say so.

## 2. Intent where trials are judged

**Today.** `intent.md` is read by `sift validate`, returned by `sift mcp`, and compared with the sentence a proposal is for. A person reviewing a trial does not see it and a judge cannot be given it.

**Proposed.**

1. One function returns the intent for a task: the text before the first `##`, then the task's own section. `sift validate` already finds the headings, so both use the same parser.
2. The trial screen shows that text beside the diff and the review buttons. This needs a drawing first, and it meets the planned work on showing intent on the Eval screen.
3. `decision_model` accepts `intent` in `state_fields`. It is off by default. The text goes in front of the diff, because a long state is cut in the middle.

**Grades that go stale.** The intent enters the grader hash only for a grader with a judge that lists it, and only the text for that task. Editing one task's section then leaves the grades of the other tasks current, and evals that do not use the field keep every grade.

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

**What has to be recorded first.** Condition 1 cannot be answered from today's files. A batch has to save, when it starts, a hash of the grader, the decisions and the known runs. The bound also depends on how many rounds were tried, so each check of a fresh batch has to be counted. Neither can be added to a batch afterwards.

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
