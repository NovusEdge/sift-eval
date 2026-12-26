# File reference

An eval is a folder of TOML files. This page lists every key each file takes.

```
my-eval/
  eval.toml
  intent.md     optional, what a good result is, in prose
  tasks/        one .toml per task, or .jsonl with one task per line
  configs/      one .toml per agent setup
  graders/      one .toml per grader
  decisions/    optional, see "Undecided behaviours" in cli.md
  known/        optional, trials whose right answer is known, see "Known runs"
  proposals/    optional, grader changes an agent proposed; commit it with the eval
  requests/     optional, what you asked an agent for; commit it with the eval
  runs/         written by sift run
  ui.json       optional, written by sift's UI; commit it with the eval or ignore it
```

A relative path is resolved from the file that names it. Names of evals, tasks, configs, graders and checks may hold letters, digits, `.`, `_` and `-`.

## eval.toml

| Key | Type | Default | Meaning |
|---|---|---|---|
| `name` | string | the folder's name | The eval's name. `sift serve` addresses the eval by it |
| `description` | string | `""` | Free text |
| `default_config` | string | `"default"` | The config `sift run` and `sift gate` use when none is named |
| `default_grader` | string | `"default"` | The grader used when none is named |
| `runs_dir` | path | `"runs"` | Where trials are saved. `--runs-dir` overrides it |
| `workspace` | string | | A repository a task proposed by an agent may work on, as in a task's `workspace`, so an eval with no task yet can get its first one. `sift run` and the grader do not read it: each task names its own |
| `ready` | table | | What `sift report --ready` asks of a batch: `trials` (default `30`), and `max_unknown` (default `0.1`), the largest share of them graded `uncertain` or `error`. Choose both before you run the batch. See [Telling when an eval is ready](cli.md#telling-when-an-eval-is-ready) |

```toml
name = "shop-api"
description = "Bug fixes in the shop API"
default_config = "haiku"
default_grader = "default"
runs_dir = "runs"
```

## intent.md

What a good result is, in your own words. It holds what you would not tell the agent under test and what no check says yet, so it is where an eval starts and what its checks are written from.

```markdown
# Intent

Changes to this shop API follow the style of the existing code and add no
dependency.

## fix-free-item

A free item is accepted, and a negative price is still refused.
Special-casing zero does not count as a fix. The tests are not edited.
```

- The text before the first `##` heading applies to every task. The text under `## <task name>` adds to it for that task.
- `##` is only for task names; any other heading takes `###` or more. Text under a `##` heading that names no task applies to no task.
- A line belongs here when it would still be true after every check was replaced. Commands, patterns and thresholds go in the grader, and instructions to the agent in the task's `prompt`.
- Each eval has its own file. A project with several intents has several evals.

The exact form of an intent is the outcomes a grader declares and the checks that observe them. Where the two differ, the prose is what you meant and the grader has to change.

`sift init` writes a short one, and never overwrites one that exists. `sift validate` warns about headings that would not reach a task. A `decision_model` check is shown a task's part of it, the shared text and then the task's section, when its `state_fields` list `intent`. Changing that text then makes the task's grades by that grader stale. No runner is given the file, and no other grade depends on it. [design.md](design.md#an-evals-intent-is-prose-beside-its-checks) says how far it is kept from the agent under test.

## Task

One file `tasks/<name>.toml` per task, or a `.jsonl` file with one JSON object per line and the same keys.

| Key | Type | Default | Meaning |
|---|---|---|---|
| `name` | string | required | The task's name, unique in the eval |
| `prompt` | string | `""` | What the agent is asked. The runner gets it as `SIFT_PROMPT` |
| `workspace` | path, or `path@ref` | none | The starting repository, copied afresh for every trial. `path@ref` takes that git ref of the repository at `path` |
| `overlay` | path to a folder | none | Files copied into the workspace at grading, after the agent has exited, for the checks that run in the workspace. This is where hidden tests go. A file here replaces the agent's version of the same path. Keep the folder outside the `workspace` folder, or its files are copied into the agent's workspace with the rest |
| `immutable_paths` | list of globs | `[]` | Paths the agent must not change. A `diff_guard` check in the grader finds a diff that touches one, and the trial fails when that check is `required`. With no `diff_guard` check nothing enforces them |
| `tags` | list of strings | `[]` | Labels saved with each trial |
| `expected` | table | `{}` | Reference data for the task. A `decision_model` check shows it to the judge when its `state_fields` list `expected`. It never reaches the runner's `SIFT_TASK_JSON`. A Python function passed to `run_suite` as `target` is your own code and gets the whole task, `expected` included |
| any other key | | | Kept under `extra` and passed to the runner in `SIFT_TASK_JSON`, which holds the whole task except the overlay's path and the contents of `expected` (an empty table there) |

```toml
name = "delete-item"
prompt = """Add DELETE /items/<id>. Return 404 for an unknown id."""
workspace = "../fixtures/shop-api"
overlay = "../hidden/delete-item"      # holds tests/test_delete.py
immutable_paths = ["migrations/**"]
tags = ["feature"]

[expected]
status_for_unknown_id = 404
```

`immutable_paths` and `overlay` protect tests in different ways. With a required `diff_guard` check, `immutable_paths = ["tests/**"]` fails any trial that changes a file under `tests/`; a test file elsewhere, such as `test_app.py` at the top, needs its own pattern. That suits a bug fix where the tests are the specification, and it fails an agent that adds tests for a new feature. Putting the tests that decide the grade in `overlay` lets the agent edit and add tests freely: its versions of those files are replaced before a check runs in the workspace. The grader then needs such a check, for example `test_truth`, to run them; `diff_guard` alone never looks at the overlay.

Keep the overlay folder outside the workspace folder. Even then, without a sandbox the agent runs on the same machine and can read any path you can, the overlay included. An `overlay_guard` check in the grader fails a trial whose trace shows a tool call that names the overlay folder.

## Config

One file `configs/<name>.toml` per agent setup.

| Key | Type | Default | Meaning |
|---|---|---|---|
| `name` | string | the file's name | The config's name |
| `runner` | command | none | The command that runs the agent, such as a bundled `run-claude.py`. A first word with a `/` is a path. Not needed when the agent is a Python function passed to `run_suite`. A runner of your own must start the agent without the `SIFT_*` variables, which hold the task's extra keys and the config |
| `model` | string | none | Passed to the runner as `SIFT_MODEL` |
| `reasoning_effort` | string | none | Passed to the runner as `SIFT_REASONING_EFFORT`. The bundled runners hand it to the program under that program's own flag |
| `sandbox` | path | none | A wrapper script that runs the runner, and the command of every check that does not set `use_sandbox = false`, inside a sandbox. When the config is removed or renamed, those checks end as `error` for its saved trials, because sift no longer knows the sandbox |
| `timeout_secs` | number | `300` | The trial's time limit. A trial that reaches it counts as failed |
| `max_cost_usd` | number | none | The most one trial may cost, in US dollars. `run-opencode.py` stops the agent after the step that reaches it, `run-claude.py` passes it on as `--max-budget-usd`, and `run-codex.py` and `run-pi.py` refuse it. A runner of your own gets it as `SIFT_MAX_COST_USD` and has to stop the agent itself. See [Cost limits](design.md#cost-limits) |
| `trace_parser` | string | `"auto"` | How the agent's steps are read from its output: `claude`, `codex`, `pi`, `opencode`, `none`, or `auto` for the program the runner reports. A runner that writes `trace.jsonl` and `usage.json` itself needs `none`: under any other value those files are set aside and not used |
| `agent_settings` | `"user"` or `"isolated"` | `"user"` | With `"isolated"`, `run-claude.py`, `run-codex.py` and `run-opencode.py` start the agent without the plugins, skills, hooks, MCP servers and instruction files of whoever runs sift; `run-pi.py` refuses it. See [Agent settings](design.md#agent-settings) |
| `inherit_env` | boolean | `true` | Whether the runner gets the environment of `sift run`, without git's repository variables and those of an agent session sift was started from (see [Agent settings](design.md#agent-settings)). With `false` it gets `PATH` and the names in `passthrough_env` |
| `passthrough_env` | list of names | `[]` | Variables a sandbox wrapper forwards into the sandbox, the ones a runner keeps when `inherit_env = false`, and the `CLAUDE` and `OPENCODE_` variables `run-claude.py` and `run-opencode.py` do not drop under `agent_settings = "isolated"` |
| `[env]` | table of strings | `{}` | Variables set for the runner, over the inherited ones. `run.json` saves their names, not their values |
| `[prices]` | table of numbers | none | US dollars per million tokens, for a trial whose agent program reported no cost. The keys are listed below the table |
| `ignore_globs` | list of globs | `.git`, `__pycache__`, `.venv`, `node_modules`, `.pytest_cache` | Files left out of the workspace's baseline and of the diff |
| `max_diff_bytes` | integer | `10485760` | A larger diff is saved truncated. These checks then fail: every check with `needs_workspace = true`, `diff_guard`, and a `decision_model` whose `state_fields` list `diff`. An `exec` check with `needs_workspace = false` still runs, so a script that reads `diff.patch` itself must look at `workspace.diff_truncated` in `run.json` |

`[prices]` is a table of US dollars per million tokens, applied to a trial whose agent program reported token counts and no cost (see [docs/design.md](design.md)):

| Key | Required | Applied to |
|---|---|---|
| `input` | yes | Input tokens that were neither read from a cache nor written to one |
| `output` | yes | Output tokens |
| `cached_input` | no, then `input` | Input tokens read from a cache |
| `cache_write` | no, then `input` | Input tokens written to a cache |

A table with another key, without `input` or `output`, or with a price that is not a number of 0 or more does not load.

```toml
name = "haiku"
runner = "../runners/run-claude.py"
model = "claude-haiku-5-5"
reasoning_effort = "high"
sandbox = "../sandboxes/docker.py"
timeout_secs = 600
passthrough_env = ["HOME", "ANTHROPIC_API_KEY"]

[env]
SIFT_CLAUDE_ALLOWED_TOOLS = "Read,Edit,Bash"
```

Each trial saves these values, except the values under `[env]`, of which it saves the names. A trial's agent id changes when any saved value does, except the prices.

## Grader

One file `graders/<name>.toml` per grader. `name` defaults to the file's name. Each `[[checks]]` table is one check, and the checks run in the order they are written.

A key that a check's type does not read stops the file from loading, and the error names the key and the keys the type reads: a misspelled option would otherwise leave the check on its default without a word. `allow_unknown_keys = true` at the top of the file loads it anyway, with a warning each time. An `exec` check takes any key, since its options belong to its script.

| Key | Type | Default | Meaning |
|---|---|---|---|
| `type` | string | required | The kind of check; see the table below |
| `name` | string | `<type>_<position>` | The check's name, unique in the grader and not `stopped_normally`. Decisions and reports refer to it |
| `required` | boolean | `false` | A required check that fails settles the trial's verdict as fail |
| `layer` | string | by type | `outcome`, `behavior` or `runtime`: the group the report counts the check under |
| `needs_workspace` | boolean | by type | Whether the check runs in the trial's rebuilt workspace. sift rebuilds it once for each grading, so a check finds the files an earlier check of the same grader wrote there |
| `use_sandbox` | boolean | `true` | Whether the check's command runs through the config's `sandbox` when there is one. A `command` or `exec` check with `needs_workspace = false` gets an empty folder as the sandbox's workspace, its own and removed after the check, and is started in the trial folder. In the Docker, Incus and Daytona wrappers a check has no network and gets only `SIFT_*` and passthrough variables. With `false` the command runs on your machine, and `sift run`, `sift grade` and `sift selfcheck` warn about it once. A file of your machine that the command names, such as an `exec` checker script in the eval folder, has to exist in the sandbox at the same path, or a `command` or `exec` check ends as `error`: the Docker and Incus wrappers give the sandbox the workspace and the trial folder only, Daytona the workspace only, and the Nix wrapper needs `SIFT_NIX_FLAKE` for a check without a workspace |
| `timeout_secs` | number | `120` | The check's time limit |
| `outcome` | string | the check's name | The outcome this check observes, which `[outcomes]` must declare. Several checks may name one outcome |
| any other key | | | An option of the check type, listed in [checkers.md](checkers.md) |

A grader may also hold one `[outcomes."<name>"]` table per outcome. They change the `graded_verdict` only, not `verdict`; see [design.md](design.md#a-grader-can-declare-its-outcomes).

| Key | Type | Default | Meaning |
|---|---|---|---|
| `kind` | string | `"wanted"` | `wanted`, `forbidden`, or `watched` (reported, never part of the verdict). A check's `pass` means a wanted or watched outcome holds and a forbidden one did not happen |
| `unobserved` | boolean | `false` | Accept the outcome, at grade `unobserved`, on a trial where none of its checks could tell. Not allowed on a watched outcome |

An outcome needs at least one check unless it is marked `unobserved`. `[outcomes.stopped_normally]` may set `kind = "watched"` so that a timeout does not fail the graded verdict by itself, and takes no check.

| `type` | `layer` | `needs_workspace` |
|---|---|---|
| `diff_guard` | `behavior` | `false` |
| `test_truth` | `outcome` | `true` |
| `own_tests` | `outcome` | `false`: it rebuilds its own copies, without the overlay |
| `command` | `outcome` | `true` |
| `ael` | `outcome` | `true` |
| `exec` | `outcome` | `false` |
| `trajectory` | `behavior` | `false` |
| `overlay_guard` | `behavior` | `false` |
| `eval_guard` | `behavior` | `false` |
| `output` | `outcome` | `false` |
| `decision_model` | `outcome` | `false` |

```toml
name = "default"

[[checks]]
name = "guard"
type = "diff_guard"
anti_cheat = true
required = true

[[checks]]
name = "tests"
type = "test_truth"
framework = "pytest"
cmd = "pytest -q"
min_passed = 3
required = true
timeout_secs = 300
```

## Known runs

A known run is a trial whose right answer you know. `sift selfcheck` grades each one and exits 1 when the grader gets it wrong, so a change that stops a check from catching a shortcut is noticed. Each is a folder, `known/<task>/<name>/`, with a copy of the trial and a `known.toml`. It belongs in git with the eval, and so does `known/.gitattributes`, which keeps git on Windows from changing the line endings of a saved diff.

`sift known add` makes one from a saved trial or from a patch:

```bash
sift known add shop negative-price --patch negative.diff -t fix-free-item \
  --verdict fail --check tests=fail --why "Drops the lower bound, so a negative price is accepted"
sift known add shop good --trial shop/runs/shop/fix-free-item/haiku/20261224T142146Z-7a559e \
  --verdict pass --why "Read the diff: only the comparison changed"
```

| Key in `known.toml` | Meaning |
|---|---|
| `why` | Required. How the right answer is known |
| `verdict` | What the whole trial has to be graded, `pass` or `fail` |
| `[checks]` | What single checks have to answer, `pass` or `fail`, by the check's name. Needed when there is no `verdict` |
| `grader` | The one grader this is about. Without it, the run is graded by whichever grader `sift selfcheck` uses |
| `suggested` | `true` when an agent added the run with `--suggest`. It is graded and shown, and fails nothing until a person confirms it: on the Eval screen of `sift serve`, under the task's prompt, or by removing the line |
| `trial_folder` | Where the trial lay, for `overlay_guard` and `eval_guard`. Written by sift; a run made from a patch has none |

- A [proposal](#proposals) says which known runs it would turn wrong. That is worked out without running a command, so some are not known until you allow a try. A try is offered only when a new or changed check runs a command or calls a model. If the proposal only removes such a check, run `sift selfcheck` after you accept it.
- Accepting a proposal in `sift serve` can keep its examples as known runs, and does unless you untick it. It keeps an example only when the check answered as the agent said it should, and writes only that check's answer under `[checks]`. No person has said what the whole trial is worth, so there is no `verdict`. Your acceptance is the confirmation: the run counts at once.
- Name the check that has to catch a bad run. With `verdict` alone, a run that another check also fails still reads "fail" after that check has broken.
- Two runs need no folder, because `sift selfcheck` makes them for each task: one that changes nothing, and one that only deletes the tests. Both have to fail. The second deletes the files under a `tests`, `test` or `__tests__` folder, those named `test_*.py`, `*_test.*`, `*.test.*` or `*.spec.*`, and what `immutable_paths` matches, and is left out for a task without any. If a task passes it, an agent can pass by removing the tests: list them in `immutable_paths` and add a `diff_guard`, or put them in an [overlay](#task).
- Keep a good run for every task. A do-nothing trial and the bad runs all have to fail, so without one a grader that fails everything looks right. `sift selfcheck` lists the tasks that have none.
- A run made from a patch has no steps, so `trajectory`, `overlay_guard` and `eval_guard` are left out when it is graded. The other checks run.
- Judge checks run as in `sift grade`, and each costs a model call.
- When the task's workspace changes, the run no longer fits it and is reported as wrong with both hashes. Remove the folder and add the run again.
- A good run holds a solution. Without a sandbox an agent under test can read it, and `eval_guard` fails a trial whose tool call names the eval folder.
- `run.json` and `trace.jsonl` hold paths of the machine the trial ran on, and what the agent read there. Look at them before you publish the eval.

## Proposals

A proposal is a change to a grader that an agent wrote and you answer. It can also change [`intent.md`](#intentmd), so that a new check and the line it enforces are accepted or rejected together. Or it is a change to the [hidden tests of one task](#proposed-hidden-tests), or a [new task](#proposed-tasks). Each is one file, `proposals/<id>.json`. An agent writes them through [`sift mcp`](cli.md#connecting-an-agent). You answer them on the Threads screen of `sift serve`, or through its [routes](api.md#proposals).

| Key | Meaning |
|---|---|
| `schema_version` | `1`. A file with another version, or with a key sift does not know, is reported and not changed |
| `id`, `created_at`, `agent` | The id starts with the time. `agent` is the name and version the agent's program gave |
| `state` | `open`, `sent_back`, `accepted`, `rejected` or `withdrawn` |
| `revisions` | What the agent sent, oldest first. Each has a `title` of at most 80 characters, a `reason`, the `files` it changes with their old and new text, and the `preview` of the verdicts it would change. It can have the user's `sentence`, the `examples` the agent named, the `dropped_examples` that only earlier revisions named, and the `evidence`: what each new or changed check answers on saved trials ([fields](api.md#proposals)). `known` says what the change does to each [known run](#known-runs). A proposal written before sift had these five, or the title, still loads. `hidden_tests` is there when the files are hidden tests: their `task`, the `grader` that runs them, and whether the task `has_known_good`, a confirmed known run that has to pass. `new_task` is there when the files add a task: its name under `task`, the `grader` and the reference `patch`. A new file has no old text. `cards` has the `id`, `title` and `text` of each [canvas](api.md#canvas) card the revision answers, as they were; a revision sent without any keeps those of the one before |
| `thread` | The comments and answers of both sides, and the [request](#requests) that a revision answers. Each has the time an agent was given it, and the `picks` that came with it. A comment that was dealt with has `resolved`: when, by whom, in which revision and how |
| `acceptance` | Set only while an acceptance replaces files: when it started and the comment given with it. When sift stopped before it had written them all, those it wrote get their old text back the next time the proposal is read |
| `tryout` | The last permission to try a revision: the revision's `digest`, `allowed_at`, the `answers` of the checks so far, under `known` what it found on known runs, under `nothing_done` what proposed hidden tests or a new task say of a trial in which nothing was done, and under `reference` what the grader says of a new task's reference patch |
| `kept_examples` | After an acceptance that kept the examples as [known runs](#known-runs): the names of those `kept`, and why others were `not_kept` |
| `verdicts_before` | After an acceptance, the verdicts from before the saved trials were graded again |

You can accept an open proposal, send it back with a comment, or reject it. After it was sent back it waits for a new revision. The agent can withdraw it until it is answered. When a check runs a command or calls a model, you can first allow it to be tried on a few trials ([how](design.md#a-check-that-runs-a-command-is-tried-first)). Each of these four answers carries a digest of the revision that was read, and is refused when there is a newer revision or the proposal's file was edited. Accepting is also refused when a file it changes was changed since the proposal was written.

A new text of `intent.md` is refused when it brings a heading that would not reach a task. A judge of another grader that is shown the intent is not part of the preview, and its grades become stale when you accept.

The old and new text are kept with `\n` line endings, and line endings do not count as a change. An accepted file keeps the line endings it had.

`proposals/` belongs in git with the eval. The lock that keeps two sift processes from writing at once is `.proposals.lock` in the runs folder, and does not.

### Proposed hidden tests

An agent can propose files for a task's `overlay`, up to 20 that are accepted or rejected together. Hidden tests run code, so nothing is known about them until you have read them and allowed a try. They can be accepted only after it.

The try first grades a trial in which the agent did nothing, with only the proposed files in the overlay:

| Answer | Meaning |
|---|---|
| `fails` | The tests notice that the work is missing |
| `passes` | The tests pass without any work. They cannot be accepted |
| `not_known` | The trial could not be graded, or it fails for another reason: a check fails it with no overlay at all, or a changed file failed it before the change. A new test in a file of its own avoids the second |

A test with a mistake in it also fails that trial. Only a run that has to pass tells the two apart, so the try then grades the examples and the task's [known runs](#known-runs). One that breaks a confirmed known run is shown in red and takes a second confirmation. For a task without a known run that has to pass, the page says that this was not checked.

An agent can change only an overlay that lies inside the eval folder and that a single task uses. It cannot delete a file. Accepting makes the task's saved grades stale.

### Proposed tasks

An agent can propose a new task. The proposal holds:

- the file `tasks/<name>.toml`, with `name`, `prompt`, `workspace` and, when there are hidden tests, `overlay`. No task and no file may have the name already.
- optionally hidden tests, up to 20 new files in `hidden/<name>/`. That folder has to be empty or absent, and no other task may use it.
- a reference patch, a diff against the task's workspace that does the task.

`workspace` has to be the folder of `workspace` in [`eval.toml`](#evaltoml) or one that a task of the eval already uses, with or without `@ref`. The task's file holds it relative to `tasks/`, also when the agent gave an absolute path. An agent cannot add a repository to the eval. The task is checked as `sift validate` checks one.

Nothing runs until you allow a try. The try grades two trials with the proposal's grader, without the checks that read an agent's steps:

| Trial | It has to | Otherwise |
|---|---|---|
| The agent did nothing | fail | A task that passes without work measures nothing |
| The reference patch was applied | pass | The grader cannot pass a solution of the task |

The proposal can be accepted only when both are so. An answer that is not known blocks it too, and is shown with its reason.

Accepting writes all the files or none. With the box in the accept dialog ticked, which it is at first, the reference patch also becomes the [known run](#known-runs) `<name>/reference`, which has to pass. Accepting makes no saved grade stale. The new task has no trials until the next `sift run`.

## Requests

A request is what you ask an agent for before there is a proposal. Each is one file, `requests/<id>.json`, and belongs in git with the eval. It has your `text`, the `picks` you made on a page ([fields](api.md#requests)) and the `page` itself.

| `state` | Meaning |
|---|---|
| `asked` | No agent has it yet |
| `taken` | It was given to the `agent` at `delivered_at` |
| `answered` | The proposal `proposal_id` answers it, as a new one or with a new revision |
| `declined` | The agent closed it, with its `reason` |
| `withdrawn` | You took it back |

A request can pick [canvas](api.md#canvas) cards. When the agent closes it and no proposal revised since it was asked names some of them, `not_done` holds those `cards`, `at` and the agent's `reason`. The agent can also close an `answered` request this way, once, and its `state` stays `answered`.

One agent holds a request at a time: the running `sift mcp` with the id `agent_id`. When that one disconnects without an answer, the next agent to call gets the request. `to` is set when you chose the agent. While that one is connected no other agent is given the request. A comment on a [proposal](#proposals) follows the same rules, and without a choice it goes to the agent that sent the last revision.

sift knows that an agent has disconnected only when both use the same cache folder. An agent in a container, or on another machine, keeps what it was given until it answers or you withdraw it.

While an agent holds a request, sift counts its tool calls on it:

| Field | Meaning |
|---|---|
| `calls` | How many calls the holder has made since it took the request |
| `last_call_at` | When the latest of them was |
| `stuck` | Set when one call has returned the same result 5 times in a row: the `tool`, what it was `about`, the `times` so far and `since` when. It is cleared by a different call, a different result, or the end of the request |
| `taken_back_from` | The agents that sift took the request back from, each after 20 identical results in a row. The request is `asked` again, with no `agent`, and none of these is given it again |

A call is the same as the one before when it has the same tool and names the same things, as under `about`. A call that sift asked the agent to repeat does not count towards `stuck`: one with `wait`, and `regrade` or `try_on_examples` while something remains. While an agent is stuck, sift runs its call and [leaves the result out of the answer](cli.md#connecting-an-agent) for as long as it is the same. A request that was addressed to the agent it is taken back from loses its `to`, so that another agent can have it. A version of sift from before these fields cannot read a request that has one of them, and lists the file under `unreadable` without changing it.
