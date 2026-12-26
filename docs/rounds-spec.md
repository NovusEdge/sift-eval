# Rounds

Rounds is a card on Observations. It shows what each change to an eval did to the verdicts of trials already saved: for each version of the eval, how many verdicts turned pass to fail and fail to pass, and whether the known runs still hold. This document says how sift keeps those versions, regrades under them and shows the result. Nothing here is built yet.

## Terms

| Term | Meaning |
|---|---|
| Version | What one grader grades a task with: its TOML, the check scripts its commands run, and the task's overlay (hidden tests). These are exactly the inputs of the grader hash today |
| Round | One version of a grader, across the eval's tasks, in the order the versions were made |
| Version hash | The grader hash with `version="any"`, as `hash_eval` already writes into each batch record |

## What exists today

- A trial keeps one grade per grader, in `grades/<grader>/`. A regrade replaces it, so the verdict under the earlier version is lost.
- Each batch record holds `hash_eval`: a hash per grader and task of the checks and decisions, at the time the batch started. That names a version but does not keep its contents.
- An accepted proposal keeps `base_text` and `new_text` of the grader file it changed. That holds the TOML of two versions, but not the scripts or overlay files, and nothing of a change made by hand.

So sift can tell that versions differ, but it can rebuild only part of an old one.

## Design

### 1. Keep each version's files

When a batch starts and when a proposal is accepted, sift copies every input of the grader hash into a version store in the eval folder:

```
.sift/versions/blobs/<sha256>          one file per distinct content
.sift/versions/<version-hash>.json     path -> blob sha, plus when and why it was made
```

Content goes by its hash, so an unchanged script is stored once. The `why` field holds the accepted proposal's sentence, or `"hand edit"` when the files changed with no proposal. A batch start that finds the version hash already stored writes nothing.

Older evals get their first versions back from accepted proposals. Each proposal's `new_text` is the version it made, labelled with its sentence. The first proposal's `base_text` is the "first version", and a later `base_text` that no proposal made was a "hand edit". Those versions take the scripts and overlay as they are now, and the card marks them "rebuilt".

A manifest also holds the grader's name, the task fields the grader hash reads (prompt, expected, intent, or the whole task for command checks), which blob is the grader, each script and each hidden test. Tasks whose inputs are the same share one version hash.

`.sift/versions/log.jsonl` has a line for each change: when, why, the grader, the tasks, the version that came into force and whether it was rebuilt. A round is one change: for each task, the version in force after it. Going back to an earlier text writes a line and no manifest, so it is a new round that reuses the grades of the old version. Rounds are numbered from the oldest, which is what `--round` and the route take.

What step 2 has to deal with, found while building step 1:

- It grades with the task fields stored in the manifest, not with today's task file.
- It needs each task's version hash. A batch record has it, but a version made by an acceptance or a rebuild is in none, so each line of the log names its tasks.
- The grader hash covers a script only when it is the first word of `cmd` and a file. With `cmd = "python check.py"`, or with a module a script imports, the version keeps no copy of the script, and step 2 grades with today's. The row should say so.
- `.sift/` is not ignored by git. Whether stored versions belong in an eval's repository is undecided.

### 2. Grade under an old version

`sift rounds <eval> [--grader G] [--batch B]` regrades trials under each stored version that has no grade for them yet. The work goes through the grading that exists today, with the version's files put in a scratch folder as the grader's source. The results go beside the current grade, never over it:

```
grades/.rounds/<grader>/<version-hash>/grade.json
```

A grade under a version never changes, because the version's files never change, so nothing gets graded twice. By default it covers the newest batch, which is what the card shows.

The server gets the same work as a route, so the card can start it and show its progress the way a regrade after an acceptance does.

As built:

- Rounds are read from `.sift/versions/log.jsonl`, one line per change of the version in force for a grader and task. Going back to an earlier text is a round of its own, and it reuses that version's grades.
- `GET /api/evals/{eval}/rounds?grader=&batch=` lists rounds newest first, each with a stable `number` (0 is the oldest), `why`, `rebuilt`, `approximate` with its reason, the judge checks not run with their provider, model and number of calls, `proposal_id` for a change an accepted proposal made, and a verdict per trial. `POST` on the same path starts grading: the five newest rounds, `all`, or one `round`. The server counts no flips: the card compares neighbouring rounds.
- When a trial's current grade was made with the version a round needs, it is copied, so a judge answer is never paid for twice.
- A round's verdict with an unasked judge check is the verdict of its other checks. The card compares two rounds only with that in view.
- An eval that has stored versions but no log yet lists no rounds until the next batch, acceptance or grading writes the log.
- A module that a check script imports is not tracked, so a change to it neither makes a round nor marks one approximate.

### 3. The card

One row per round, newest first. Every row is compared with the round before it:

- The time of the change, and its `why`: the proposal's sentence, linked to the proposal, or "hand edit".
- Verdicts that turned pass to fail, and fail to pass. Each count opens the trials behind it.
- Known runs: "held 6 of 6", or the ones that broke, in the fail colour.
- An open proposal shows as the next round, drawn dashed, with the figures its `per_task` already has.

A round with no grades yet shows "not graded" and a button that starts step 2.

## Decisions

1. **Judge checks wait for the person.** Command checks are graded as soon as a round is. A judge check costs one model call per trial per version, so it waits for a button that shows the estimated cost first. Until then the row says which checks it has no answer from, and its counts leave them out.
2. **The card shows the last 5 rounds.** A "show older" link lists the rest, and an older round is graded only when it is opened.
3. **Rebuilt versions stay, marked.** A row rebuilt from a proposal carries a "rebuilt" tag, which says its scripts and hidden tests are today's, so its flips can include changes those files made since.

## Work, in order

1. Version store, written at batch start and on acceptance, with the rebuild from proposals. Server only, with tests.
2. `sift rounds` and the server route, grading into `grades/.rounds/`.
3. The card on Observations, plus a `rounds` field in the summary API.

Each step lands as its own pull request.
