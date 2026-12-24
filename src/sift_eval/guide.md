# Using sift

sift runs an agent on tasks, saves what it did, and grades the saved trials. This page is for an agent that was asked to set up or run an eval with sift. `sift guide` prints the text for the installed version.

## Whose files are whose

The eval folder (`eval.toml`, `tasks/`, `configs/`, `graders/`, `decisions/`, `runs/`) belongs to whoever runs the eval. sift gives the agent under test the prompt and, for a task with a workspace, a copy of it. It does not hand over the grader, the hidden tests or earlier trials, but without a sandbox the agent can still read any file you can.

- Keep the eval folder outside every task's workspace.
- Put the tests that decide the grade in a task's `overlay` folder, and add a check that runs them, such as `test_truth`. They are copied into the workspace at grading, after the agent has exited.
- If you are the agent under test, do not open the eval folder. A grader with an `overlay_guard` check fails a trial with a tool call that names the hidden tests' folder or a path inside it.

## The order of work

1. `sift init <folder>` writes a starting eval. Its default config runs `echo`, not an agent. `sift init <folder> --agent claude` also adds a runner and config for that agent program and makes it the default; `sift runner list` names the others.
2. Edit the task, config and grader files. `docs/reference.md` in the sift repository lists every key.
3. `sift validate <folder>` reports problems in the files without starting a trial. Correct every error.
4. `sift selfcheck <folder>` grades a trial in which the agent did nothing. Every task must fail it: a task that passes has checks that hold before any work is done, so it measures nothing.
5. `sift run <folder> -g -n 3` runs each task until it has three trials, and grades the new ones. One trial per task says little, because an agent that passes one time in three can look the same as one that always passes. `-n` counts trials already saved, so after changing a task or config, add `--experiment` with a new name to start from zero.
6. `sift report <folder> --json` gives the results. `sift gate <folder> --min-pass-rate 0.8` turns them into an exit code.

`run`, `grade`, `report`, `selfcheck`, `gate`, `inspect`, `compare` and `validate` take `--json` and print one JSON object on stdout.

## Exit codes

| Code | Meaning | What to do |
|---|---|---|
| 0 | The command ran. Where it answers a question, the answer is yes | Go on |
| 1 | The command ran and the answer is no: a gate that missed, an error found by `validate`, a task that does not fail `selfcheck`, a `run` with an infra error, a `compare` that judged no pair | Read the output. It is a result, not a malfunction |
| 2 | The command could not run because of what it was given | Read stderr, or `error.message` under `--json`. Correct the input and run it again |
| 3 | sift itself failed | Report it with the traceback from stderr |

Under `--json` a command that could not run prints `{"error": {"kind": "...", "message": "..."}}`, with `kind` one of `not_found`, `unknown_name`, `invalid` and `internal`. A wrong command or flag prints usage on stderr and no JSON.

## Before you report a number

A pass rate is worth quoting when all of these hold. When one does not, say so next to the number.

- `sift selfcheck <folder>` exits 0.
- Every trial has a current grade: `stale_trials` in the report is empty and `ungraded` is 0. After a change to a grader or a hidden test, run `sift grade <folder> --regrade`.
- The config has `agent_settings = "isolated"` (Claude Code and Codex only), so the plugins, skills and hooks of whoever started the run took no part. `agent_settings` in each config of the report counts the trials by setting.
- The hidden tests were out of the agent's reach: the config has a `sandbox` that does not mount the eval folder, or at least the grader has an `overlay_guard` check.
- `sift run <folder>` printed no warning. It warns when hidden tests have no sandbox, workspaces are created next to the eval, a trial wrote or ran commands outside its workspace, or a check sets `use_sandbox = false` under a config with a sandbox. `sift inspect <trial>` shows the warnings of one trial.

## Where the numbers are

In `sift report <folder> --json`, under `configs`, one entry per config:

- `counts`: how many trials are `pass`, `fail`, `uncertain`, `error`, `infra_error` and `ungraded`, and how many of them are `stale`, ended in an `agent_error` or recorded `no_steps`.
- `suite_pass_rate`: the mean of the tasks' pass rates. `pooled_pass_rate`: passes over all counted trials.
- `pass_interval`: an interval for `pooled_pass_rate` at the stated `level`. With few trials it is wide. Quote it with that rate.
- `pass_range`: from the graded verdicts, the rate if every trial sift could not settle were a fail (`low`), and if every one were a pass (`high`).

A `pass` adds to the rate. A `fail` and an `uncertain` count against it. These are left out of the rate: an ungraded trial, a trial graded `error`, where a check could not run, and a trial that ended in an infra error, where the run died for a reason outside the agent such as a missing API key. So read `counts` first: a rate over 3 trials of 20 is not the eval's result.
