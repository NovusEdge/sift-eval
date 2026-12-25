# North star: evals shaped from intent

December 2026. This note describes where sift is headed and how much of it exists today. Everything marked proposed is a direction, not a commitment to a design.

## The loop

The goal is to make evals iterative. What changes from round to round is the eval, not the agent under test. You rarely know everything that "the agent did the right thing" means before seeing what agents do, so the eval starts from a rough intent and each round makes it more exact.

You state what you want an agent to do. A separate agent turns that intent into an eval. Two things then show where the eval falls short:

- **Undecided behaviours.** Sift lists what the runs did that no check reads, such as a tool that was called or a file that was changed. You decide each line: add a check for it, or ignore it.
- **A trial judged wrong.** If you find a trial with the wrong verdict, you can say why, and the reason becomes a check. The list cannot show this case: a patch that hardcodes the expected value changes the same file as a real fix.

The second is optional. You do not have to review single trials for the loop to work. Each round reuses the trials already run.

```mermaid
flowchart LR
    intent["Intent<br/>written by you"]
    shaper["Eval-shaping agent<br/>(not the agent under test)"]
    eval["Eval<br/>tasks, graders, hidden tests"]
    trials[("Frozen trials<br/>runs/")]
    grades["Grades"]
    uncovered["Behaviours no check reads<br/>listed by sift"]
    decide["You decide each line"]
    wrong["You explain why a trial<br/>was judged wrong (optional)"]

    intent --> shaper --> eval
    eval -->|"sift run"| trials
    trials -->|"sift grade"| grades --> uncovered --> decide
    grades -.-> wrong
    decide -->|"add a check, or ignore"| shaper
    wrong -.->|"add or fix a check"| shaper
    eval -.->|"sift grade --regrade<br/>no new agent runs"| grades
```

Two properties make the loop affordable and trustworthy:

- Revising the eval must not require new agent runs. Otherwise every round of feedback pays for the agent again, and people stop iterating.
- The eval must come from someone other than the agent being evaluated. An agent that writes its own tests can write tests it already passes.

## What exists today

| Step | Status | Where |
|---|---|---|
| Fixed starting state | Shipped | `workspace` with `@<ref>`, baseline tree hash checked on every grade |
| Frozen trials | Shipped | `runs/`, see [design.md](design.md) |
| Regrading without new runs | Shipped | `sift grade --regrade`, `grader_hash` staleness tracking |
| Hidden tests the agent cannot see | Shipped | task `overlay`, copied in after the agent exits |
| Checks that resist gaming | Shipped | `diff_guard`, `test_truth`, `own_tests`, `trajectory` |
| Judge that can say it is unsure | Shipped | `decision_model` with the `uncertain` band |
| Human review of a trial | Shipped | `sift serve` writes `grades/_human/<reviewer>.json` |
| Agreement between people and grades | Shipped | `sift report --disagreements`, see [cli.md](cli.md#comparing-grades-with-human-reviews) |
| List of behaviours no check reads | Shipped | `sift report --undecided` with `decisions/<grader>.toml`, see [cli.md](cli.md#listing-what-no-decision-covers). How a run stopped is not listed |
| Saved runs with a known answer, right or wrong, to test the eval | Partly shipped | `known/`, `sift known add` and `sift selfcheck`, see [reference.md](reference.md#known-runs). A proposal says which ones it would turn wrong. Accepting such a proposal does not ask twice yet |
| Intent as its own input | Partly shipped | `intent.md` in the eval folder, see [reference.md](reference.md#intentmd). `sift init` writes one and `sift validate` checks its headings. An agent reads it through `sift mcp`, and `sift serve` says whether it holds the sentence a proposal is for. A judge is shown a task's part of it on request. A reviewer is not shown it yet |
| Eval-shaping agent | Partly shipped | `sift mcp` lets your own agent propose a change to a grader. The proposal shows what the check answers on saved trials, and you comment on it and accept it in `sift serve`, see [cli.md](cli.md#connecting-an-agent). It cannot propose tasks, hidden tests or script files |
| Records complete enough to learn from | Shipped | The bundled runners record each trial's steps in `trace.jsonl` by default, and the report counts trials without one; a Python target or custom runner still has to record its own. After a failed required check the later checks still record an answer, except judge checks, which wait for `--all-checks`. A run saves the sift version, and the agent program's version and the model the provider reports when the runner supplies them |
| Forecast of a trial's answers | Proposed | none |

The loop is open after the list: `sift report --undecided` shows what no decision covers. An agent can propose the check for a line, and you still write each decision by hand. The stop rule is not built. `sift serve` and `sift report --disagreements` let you review single trials and compare the reviews with the grades. The loop above does not depend on them.

## Proposed build order

Each step is useful without the ones after it.

1. **Measure agreement (shipped).** `sift report` compares human review files with grader verdicts and shows where they disagree. This turns review into a signal that a check may be wrong, and needs no new agent.
2. **Record enough to learn from (shipped).** Save the steps of every trial, the answer of every check, and the versions of the agent, its model, the task and the eval. None of this can be added to a trial after it ran, so it comes before any use for it.
   - **Steps (shipped).** Recording is on by default for the bundled agents. A trial without steps says so in `sift inspect`, and the report counts them. Steps let a check see what the final diff hides, such as a test that was edited and then put back. They come from the agent program's own output, so they are self-reported. A recorder outside the agent waits until a real case gets past them.
   - **Answers (shipped).** A failed required check still fails the trial, but it no longer stops the checks after it: the ones that cost nothing run anyway and are saved as not counted, and judge calls run on request with `sift grade --regrade --all-checks`.
   - **Versions (shipped).** A run keeps a copy of the task and the agent config and a hash of the starting files, and a grade keeps a hash of the eval. A run also saves the sift version, the agent program's version and the model the provider reports; see [design.md](design.md#running-a-trial-and-grading-it-are-separate-steps). Codex does not print its model, so that field is empty for it. A provider can still change a model behind the same name, and no field shows that.
3. **List what no check reads.** After grading, print the tools called and files changed that no check covers, with the number of trials that show each. You add a check for a line or mark it ignored, and `sift grade --regrade` rescores the same trials. Keep saved runs that are wrong on purpose, such as a no-op or a run that deletes the tests, and fail the eval when one of them passes. [formalism.md](formalism.md) part 6 gives the stop rule. This step needs step 2. The list is shipped as `sift report --undecided` and the saved runs as `sift known add`; the stop rule is not.
4. **Give intent a home.** Keep intent apart from the prompt, so a grader and a reviewer can both be held to the same description of a good outcome. The place is shipped: `intent.md` in the eval folder. A judge can be given it too. Showing it to a reviewer is not shipped.
5. **Shape evals from intent.** An agent reads the intent, the starting state and the uncovered behaviours from step 3, and proposes changes to graders, rubric questions and overlay tests. Its output is a diff for you to accept, not an edit applied directly. After you accept a change, `sift grade --regrade` rescores the existing trials. Changes to graders are shipped through `sift mcp`; overlay tests are not.
6. **Forecast a trial from saved trials.** Before a trial is graded, say how likely each answer is. The forecast comes from counts over earlier trials of the same task and, where steps are recorded, from the trials that began the same way. It is saved before the result is known. The gap between forecast and result ranks trials for review, and a gap that grows over many trials suggests the agent has changed. A forecast never replaces a grade in the pass rate. This step needs step 2 and not steps 3 to 5.
7. **Train a forecaster (optional).** Once step 2 has collected enough trials, train a model to make the same forecast. Keep it only if it beats step 6 on trials held back from training. It has to be retrained when the agent changes.

## Open questions

- How fine is a behaviour: tool names and file paths only, or also tool arguments and what a diff changes inside a file? A finer list catches more and gives you more lines to decide.
- Who reviews the shaping agent's changes once there are too many to read one by one?
- How many trials does a trained forecaster need? One user's runs may give hundreds per task, so trials may have to be pooled across users.
- Should a forecast be allowed to stop a trial early? A wrong forecast would end a trial that would have passed, which lowers the pass rate.
