# Eval gaps discussion

Working notes on what sift still needs before a person can trust an eval that an agent helped write. An outside review named these gaps on 2026-12-25, and each was checked against the code. Gaps 1, 4, 5 and 7 and half of gap 2 are done. The user agreed to the order and to the answers under [Settled](#settled). The details of each design can still change when it is built.

## Order

| # | Gap | What we need | Needs first | Status |
|---|---|---|---|---|
| 1 | Nothing tests the grader itself, apart from a do-nothing trial | [Known runs](#1-known-runs) | | Built |
| 2 | A reviewer and a judge do not see the intent | [Intent where trials are judged](#2-intent-where-trials-are-judged) | | Built for judges, not for reviewers |
| 3 | An agent can propose only a change to one grader file | [Proposals for hidden tests and tasks](#3-proposals-for-hidden-tests-and-tasks) | 1 | Steps a to c of four are built |
| 4 | Nothing says when an eval is good enough to stop | [Stop rule](#4-stop-rule) | 1 | Built as a command, not in the UI |
| 5 | A trial that could reach its hidden tests looks like any other | [Hidden tests without a sandbox](#5-hidden-tests-without-a-sandbox) | | Built, a light wrapper is open |
| 6 | A judge's probabilities are not checked | [Judge calibration](#6-judge-calibration) | 1, and labels | Waits for data |
| 7 | `why.md` called sift one small package | [Wording](#7-wording) | | Done |

Gaps 1, 2, 5 and 7 can start in any order. Known runs come first because gaps 3, 4 and 6 use them.

## 1. Known runs

A known run is a saved trial whose right answer is already known. Regrading the known runs after a change to a grader shows whether the grader still gets them right.

**Built.** `sift known add` keeps a saved trial or a patch in `known/`. `sift selfcheck` grades the known runs beside its do-nothing trial and names the tasks for which none has to pass, and `sift validate` checks their files. A proposal says which of them it would turn wrong, and a try grades those that only a command or a model can tell about. The proposal's page lists the broken ones in red, and accepting it then takes a tick beside their names. The format and its limits are in [reference.md](reference.md#known-runs). Two points differ from the first design:

- There is no `--judges` option. A known run is graded as `sift grade` would, judges included, because a verdict of `pass` cannot be confirmed without them.
- A run made from a patch is graded without `trajectory`, `overlay_guard` and `eval_guard`. It has no steps, so the two guards answer `uncertain` on it, and no such run could be graded a pass.

A proposal's examples become known runs when the person accepts it, unless they untick that. They fill in `[checks]` only, because that one check should pass on a trial does not make the whole trial good. An example on which the check does not answer as the agent said is left out.

`sift selfcheck` also grades a run that only deletes the tests, for each task that has test files or `immutable_paths`. It makes the run each time and keeps no folder for it, because a folder would have to be made again whenever the workspace changes.

A person confirms a suggested run on the Eval screen, where it stands under its task's prompt with its diff and output. The server takes the confirmation only for the files the person read.

`sift gate` does not run them. It only reads grades, so CI calls `sift selfcheck` beside it.

## 2. Intent where trials are judged

**Built.** `decision_model` accepts `intent` in `state_fields` and then shows the judge the shared text and the task's own section, before anything else. It is off by default. The text for a task enters the grader hash only where a judge is shown it, so evals that do not use the field keep every grade. See [checkers.md](checkers.md#example-grader-diff_guard--ael--vertex-decision_model).

**Not built.** The trial screen shows that text beside the diff and the review buttons. This needs a drawing first, and it meets the planned work on showing intent on the Eval screen.

**Limit.** The judge gets prose that a person may have left vague. Intent gives the judge context for its questions and does not replace them.

## 3. Proposals for hidden tests and tasks

**Today.** A proposal changes a grader the eval already has, and `intent.md` with it when the agent adds a line there. A proposal of its own changes the [hidden tests of one task](reference.md#proposed-hidden-tests), or adds a [new task](reference.md#proposed-tasks). A `command` check can carry a short script in `cmd`.

**Proposed.** Let a proposal hold several files that are accepted or rejected together, and add kinds of file one at a time:

| Step | A proposal may also change | What the person sees as evidence |
|---|---|---|
| a (built) | A line of `intent.md`, with the check that enforces it | As now. A judge that is shown the intent is tried with the new text |
| b (built) | Files in a task's `overlay` folder | The new test's answer on a do-nothing run, on the known runs and on saved trials |
| c (built) | A new task | Its do-nothing trial fails and a reference patch passes |
| d | A script for an `exec` check | The answers of the try step |

- A hidden test runs code, so its evidence always comes from the try step, after the person has read the test and allowed it.
- A hidden test that passes the do-nothing run cannot be accepted, because it measures nothing. The other hidden tests of the task fail that run already, so it is graded with only the proposed files in the overlay. On the 11 tasks of the shop sample, the check then failed with each task's real hidden test and passed with a test that asserts nothing. This needs a check that passes with no overlay at all, which it did on all 11. Where it does not, the answer is "not known".
- A test that is broken fails the do-nothing run too. Only a run that has to pass tells the two apart, which is why known runs come first. A hidden test that fails a confirmed known-good run is shown in red and takes a second confirmation, as for a grader, because the known run can be the one that is wrong.
- A proposal of hidden tests can be accepted only after it was tried.
- Only an overlay inside the eval folder can be changed, and only one that a single task uses. The path is relative to the task's file, so `../hidden/delete-item` in reference.md lies inside the eval.
- A new task works on a folder that a task of the eval already uses. Its reference patch is graded as a known run made from a patch is, and becomes one on acceptance.
- Accepting writes all the files or none. When sift is stopped between two of them, the next read of the proposal puts the old text back.
- Step d waits for [#135](https://github.com/NovusEdge/sift-eval/issues/135): an `exec` script does not run inside the Docker, Incus or Daytona wrapper.

## 4. Stop rule

**Built.** `sift report --ready` says for each task and config whether the eval is ready, or names what is missing. [cli.md](cli.md#telling-when-an-eval-is-ready) has the conditions. Four points differ from the first design:

- It counts rounds from the batches on disk, so no check of a batch has to be recorded. A batch that was large enough is a round whether anyone looked at it or not.
- It runs nothing. `sift selfcheck` saves what it found, and `--ready` asks for a new one when the grader or a known run has changed.
- A new known run does not ask for a new batch, which would have made adding one cost 30 agent runs.
- The figure it prints was described as holding "at 95% confidence" once the rule has stopped. The calculation does not give that. [formalism.md](formalism.md#6-refinement-and-the-loop) now says what it gives.

**Not built.** The UI does not show it, and `sift gate` has no option for it.

## 5. Hidden tests without a sandbox

**Today.** Sift ships Docker, Incus and Daytona wrappers. Without one, the agent runs as the user and can open the overlay folder. `sift run` warns, and `overlay_guard` catches a tool call that names the folder. [design.md](design.md#a-workspace-is-rebuilt-from-the-baseline-never-kept) lists the reads it misses.

**Built.** A trial whose hidden tests were within reach is marked in `sift inspect`, on its page and in the counts of `sift report`, trials from before this included. `sift gate --require-sandbox` fails on them, for a CI that must not depend on a warning being read.

**Open.** A light wrapper that hides only the eval folder would remove the need for an image. Linux, macOS and Windows each need their own mechanism, so the options have to be researched before one is chosen.

**Not proposed.** A longer pattern list for `diff_guard`. A shortcut that got through becomes a known run, and the check that catches it can be an `extra_patterns` entry or a check of its own.

## 6. Judge calibration

**Today.** A judge question passes at a probability of 0.8 or more and fails at 0.2 or less. Nothing checks that answers at 0.8 are right about 80% of the time.

**Why it waits.** The sample evals hold no human review, and none of their graders uses a judge. There is nothing to measure yet.

**Proposed for later.** For each judge question, compare its answers with known runs and human reviews, and print how many of the confident ones were wrong. A label has to be about the question: a review of the whole trial says little about one question of five.

The number of labels needed is small enough to state. If none of 14 confident answers is wrong, the error rate is below 20% at 95% confidence. With 30 it is below 10%.

## 7. Wording

- `why.md` said sift combines its pieces "in one small package", while the repository also holds a server, an MCP server and a UI. It now says that running, grading and reporting need only the standard library, and that the rest needs packages which are installed with sift.
- The review also said sift does not fit chat, RAG or agents without a workspace. That is the intended scope, and `why.md` already sends prompt and chat evals elsewhere. Nothing to change.

## Settled

The user agreed to these on 2026-12-25:

1. A proposal that breaks a known run is not blocked. The person sees the run in red and confirms a second time, because the known run itself can be wrong. formalism.md rejects such a proposal outright, so sift differs from it here.
2. An agent may suggest a known run, and it counts only after a person confirms it. A label from the agent that also writes the checks proves little.
3. A trial with reachable hidden tests is marked and not refused, with the `sift gate` option for CI. Refusing would break every eval that has hidden tests and no sandbox.
