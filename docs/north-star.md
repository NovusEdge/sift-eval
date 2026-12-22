# North star: evals shaped from intent

December 2026. This note describes where sift is headed and how much of it exists today. Everything marked proposed is a direction, not a commitment to a design.

## The loop

The goal is to make evals iterative. A person states what they want an agent to do. A separate agent turns that intent into an eval. People review the graded results, and the eval is revised wherever they disagree with it. Each round reuses the trials already run.

```mermaid
flowchart LR
    intent["Intent<br/>written by a person"]
    shaper["Eval-shaping agent<br/>(not the agent under test)"]
    eval["Eval<br/>tasks, graders, hidden tests"]
    trials[("Frozen trials<br/>runs/")]
    grades["Grades"]
    review["Human review"]

    intent --> shaper --> eval
    eval -->|"sift run"| trials
    trials -->|"sift grade"| grades --> review
    review -->|"disagreements"| shaper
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
| Checks that resist gaming | Shipped | `diff_guard`, `test_truth`, `trajectory` |
| Judge that can say it is unsure | Shipped | `decision_model` with the `uncertain` band |
| Human review of a trial | Partly shipped | `sift serve` writes `grades/_human/<reviewer>.json`; only the UI reads these files |
| Agreement between people and grades | Proposed | nothing compares human verdicts with grader verdicts yet |
| Intent as its own input | Proposed | a task has a `prompt`, which is the instruction to the agent, not a statement of what a good outcome is |
| Eval-shaping agent | Proposed | none |

Everything up to and including regrading is in place. The loop is open at the review step: a person's judgement is saved but changes nothing.

## Proposed build order

Each step is useful without the ones after it.

1. **Measure agreement.** Have `sift report` compare human review files with grader verdicts and show where they disagree. This turns review into a signal that says which checks are wrong, and needs no new agent.
2. **Give intent a home.** Add a place for intent that is separate from the prompt, so a grader and a reviewer can both be held to the same description of a good outcome.
3. **Shape evals from intent.** An agent reads the intent, the starting state and the disagreements from step 1, and proposes changes to graders, rubric questions and overlay tests. Its output is a diff for a person to accept, not an edit applied directly. After a change is accepted, `sift grade --regrade` rescores the existing trials.

## Open questions

- Where does intent live: a field in the task TOML, or a separate document the task points to?
- How does the eval avoid overfitting to the trials people happened to review? Holding back some reviewed trials to test each revision is one option.
- What counts as the shaping agent agreeing with people: matching verdicts only, or also matching the reasons given in the review notes?
- Who reviews the shaping agent's changes once there are too many to read one by one?
