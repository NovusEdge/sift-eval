# CLI reference

Run `sift <command> --help` for every flag. `--runs-dir DIR` is accepted by every command that reads or writes trials. `sift --version` prints the installed version, followed by the commit when sift was installed from git.

| Command | Does |
|---|---|
| `sift init [dir] [--template coding-agent\|python-agent] [--agent NAME] [--force]` | Scaffold a suite, named after its folder. `--agent claude\|codex\|pi\|opencode`, repeatable, also writes `runners/run-NAME.py` and `configs/NAME.toml`, and makes the first one the default config. Coding-agent template only. Also writes `AGENTS.md`, the text of `sift guide`; an `AGENTS.md` that sift did not write is never overwritten |
| `sift runner add NAME <eval-dir> [--force]` | Write the same two files into an existing eval. Exits 2 if either exists and `--force` is not given |
| `sift runner list` | The bundled runners |
| `sift run <suite> [-c CONFIG] [-t TASK] [-m MODEL] [-n N] [-j JOBS] [-g [GRADER]] [--experiment NAME] [--json]` | Run trials until each task and config has `N`, optionally grading each one. `--experiment` saves a name on every trial the call starts, and `N` then counts only trials with that name |
| `sift grade <suite> [-g GRADER] [-c CONFIG] [-t TASK] [--regrade] [--all-checks] [-j JOBS] [--json]` | Grade saved trials; `--regrade` replaces existing grades; `--all-checks` also runs judge checks on trials a required check already failed |
| `sift report <suite> [-g GRADER] [--by-task] [--k K] [--uncertain] [--disagreements] [--undecided] [--batch ID] [--experiment NAME] [--agent ID] [--compare per-task\|pooled\|none] [--json\|--md]` | Pass rates with a 95% interval, whether each pair of configs can be [told apart](design.md#intervals-and-comparisons), `pass@k` and `pass^k`, cost per successful task, p50/p95 duration, agreement with human reviews |
| `sift selfcheck <suite> [-c CONFIG] [-g GRADER] [-t TASK] [--json]` | Grade, for each task, a trial in which the agent did nothing, and exit 1 unless every task fails it. A task that passes has checks that hold before any work is done, so it measures nothing. No agent is started, no trial is saved, and judge checks are skipped as in `sift grade`. The checks run in `CONFIG`'s sandbox, and a warning on stderr (`warnings` with `--json`) names each check that sets `use_sandbox = false` and so runs outside it |
| `sift validate <suite> [--json]` | Report every problem in the eval's files without starting a trial, and exit 1 if any is an error. Each file is loaded on its own, so one bad file does not hide the next |
| `sift guide` | Print how an agent uses sift: whose files are whose, the order of work, exit codes, and what makes a result believable. `sift init` leaves the same text in the new folder as `AGENTS.md` |
| `sift gate <suite> [--min-pass-rate R] [--min-trials N] [--baseline FILE] [--max-regression R] [--json] ...` | Exit 1 if a CI threshold is not met |
| `sift inspect <trial_dir> [--grader GRADER] [--json]` | Print one trial and its grades |
| `sift compare <suite> --config-a A --config-b B [--provider vertex\|ollama\|system_one] ...` | Pairwise A/B judging, run in both orders, by a judge model over saved trials; no agent runs. The judge is served by Ollama on this machine unless `--provider` says otherwise. Exits 1 when no pair was judged |
| `sift serve [path ...] [--host HOST] [--port PORT] [-g GRADER] [--allow-remote-writes]` | Local web UI and JSON API for diffs, traces and human review. A path is an eval or a folder of evals; see [Serving several evals](#serving-several-evals) |

With `rich` and `rich-argparse` installed, as they are by default, the plain `report` tables, `gate` results, the grades in `inspect`, `--help`, and the progress bar and summary line of `run` are styled on a terminal. Piped, `--json` and `--md` output are unchanged.

## JSON output

`run`, `grade`, `report`, `selfcheck`, `gate`, `inspect`, `compare` and `validate` take `--json` and print one JSON object on stdout. Exit codes are the same as without it. Warnings stay on stderr. When the command cannot run, stdout holds one object, `{"error": {"kind": "...", "message": "..."}}`, and stderr one line, `sift <command>: <message>`.

| Command | Keys |
|---|---|
| `run --json` | `batch_id` (the id saved on every trial this call started), `warnings` (what holds for the whole call, such as hidden tests an unsandboxed agent can read, workspaces created next to the eval, trials that wrote outside their workspace, or checks that set `use_sandbox = false` under a config with a sandbox; also printed on stderr), `experiment`, `executed`, `ok`, `agent_error`, `infra_error`, `graded`, and `trials`: a list of `dir`, `task`, `config`, `status` |
| `grade --json` | `warnings` (the checks that set `use_sandbox = false` under a config with a sandbox; also printed on stderr), `graded`, `current`, `stale`, `infra_skipped`, and `grades`: a list of `dir`, `verdict` for every trial it looked at, including grades that were already current or stale. Trials counted in `infra_skipped` are not listed |
| `selfcheck --json` | `ok` (every task failed the trial in which nothing changed), `config`, `grader`, `warnings` (the checks that set `use_sandbox = false` under a config with a sandbox), and `tasks`: a list of `task`, `verdict` (`fail` is the good one; `null` when the trial could not be graded, with the reason in `error`) and `checks` (check name to its verdict) |
| `gate --json` | `passed`, `config`, `reasons`. Printed on stdout for a failure too; without `--json` a failure goes to stderr |
| `report --json` | Per config, next to the rates: `agent_env` (a list of `names` and `trials`: how many trials started with each set of agent-program variables), `cost_runs` (`reported` and `total`: how many of the trials that ran reported a cost, so a missing `cpst_usd` can be told from a free run), `agents` (agent id to `program`, `version`, `model`, `trials`), `batches` and `experiments` (id or name to a trial count), and `agent_settings` (`user` or `isolated` to a trial count, see [Agent settings](design.md#agent-settings)). Trials with no batch, no experiment or no reported settings are counted under `untracked`. `checks` maps each check to its `layer`, `ran`, `fail`, `uncertain` and `error` trial counts, `failed_trials`, and to `tasks` with the same five counts per task. `fail` counts every trial the check failed, and `failed_trials` those of them that were graded fail: a trial graded error can hold a failed check, so only `failed_trials` gives the check's share of the failed trials. A check that ran after a required check had already failed the trial is left out of `checks`; the pass shares under `layers` include it. `pass_interval` (`low`, `high`, `level`) is the exact interval for `pooled_pass_rate`, or `null` with no graded trial. At the top level, `all_passed` is true when at least one trial passed and none was graded fail, uncertain or error, and `comparisons` has one item per pair of configs: `a`, `b`, `method` (the `--compare` mode), `p_value`, `separated` (p below 0.05), `better` (a config, or `null` when not separated), and the counts used, `tasks_compared`, `a_higher` and `b_higher` for `per-task` or `a_pass`, `a_not_pass`, `b_pass` and `b_not_pass` for `pooled`. It is empty with one config or `--compare none` |
| `inspect --json` | `run` (the contents of `run.json` plus `agent_id`), `trace` (every event, where the text form shows the first 30), `grades` keyed by grader |
| `validate --json` | `ok` (false when any problem is an error) and `problems`: a list of `severity` (`error` or `warning`), `file` (relative to the eval folder) and `message` |

A `dir` from `run --json` is the argument `inspect` takes:

```bash
sift run evals -n 3 -g --json | jq -r '.trials[] | select(.status != "ok") | .dir'
```

## Exit codes

| Code | Meaning |
|---|---|
| 0 | The command ran. Where it answers a question, the answer is yes |
| 1 | The command ran and the answer is no: `sift gate` missed a threshold, `sift validate` found an error, `sift selfcheck` found a task that does not fail a run that changes nothing, `sift run` had a trial with an infra error, `sift compare` found no trials to pair or the judge answered for no pair |
| 2 | The command could not run because of what it was given |
| 3 | sift itself failed. The traceback is on stderr |

The `kind` of a JSON error says which, and a caller can branch on it:

| `kind` | Exit code | When |
|---|---|---|
| `not_found` | 2 | A folder or file is not there: an eval with no `eval.toml`, a trial folder with no `run.json` |
| `unknown_name` | 2 | A task, config or grader name the eval does not have, given to `sift run`, to `sift grade -g` or to `sift selfcheck`. Elsewhere a name filters the saved trials, and one that matches nothing gives an empty result |
| `invalid` | 2 | A file that does not parse or holds a key sift does not read, options that cannot be combined, or something the operating system refused: a file that cannot be read, a port already in use |
| `internal` | 3 | sift failed in a way it does not explain: a bug, or a value in a file that it does not check |

A wrong command line, such as a flag that does not exist, is reported by the argument parser: usage on stderr, exit 2, and no JSON. `SIFT_DEBUG=1` adds the traceback to an exit 2.

A reader that closes the pipe early, as `head` does, ends the command with exit code 141 and no message.

## Checking an eval's files

`sift validate <suite>` reads the eval's files and runs nothing: no check's command, no runner, and no saved trial is read. Run it after writing or changing an eval and before the first `sift run`.

| Severity | Problem |
|---|---|
| error | A file that does not parse |
| error | A key in `eval.toml` or a config file that sift does not read, with the nearest key it does read. Loading ignores such a key, so a misspelt `sandbox` would run the agent with no sandbox |
| error | A key a check does not read, a key at the top of a grader that sift does not read, an outcome no check observes, and whatever else stops a grader loading |
| error | A check type sift does not have, with the nearest one it has |
| error | A check that cannot run as written: `cmd` or `framework` missing, a regex that does not compile, or a grader with no checks |
| error | A key of the wrong type, such as a string where a list belongs, or a `trace_parser` sift does not have |
| error | An eval with no task |
| error | Two tasks, configs or graders with one name |
| error | `default_config` or `default_grader` that names nothing |
| error | A task's workspace folder, workspace ref or overlay folder that is not there |
| error | A config's runner or sandbox, or an `exec` check's script, that is given as a path and is not there, not a file or not executable. A bare program name is looked up when it runs and is not checked |
| warning | A task with no workspace under a check of the default grader that needs one |
| warning | A task key that looks like a misspelt `overlay`, `workspace`, `immutable_paths` or `prompt` |
| warning | A decision that names a check or task the eval does not have |
| warning | A decisions file for a grader the eval does not have |
| warning | A task with an overlay, a config with no sandbox, and a default grader with no `overlay_guard` check |
| warning | The eval folder lies inside a task's workspace folder, so every copy of the workspace holds the eval's files |

A clean result means the files are consistent, not that the eval measures anything. It does not start the runner, so a config with no `runner` and a script passed as an argument (`python3 ../check.py`) are not looked at. `sift selfcheck` is the next step: it runs the checks on a trial in which the agent did nothing.

Other keys in a task file that sift does not read are kept for the runner and are not reported. What needs the whole eval (the defaults, decisions, the warnings about hidden tests and workspaces) is checked whenever the eval loads. A file that does not load hides those, so fix it and run the command again.

Exit code 0 means no error; warnings do not change it. 1 means at least one error. 2 means the folder has no `eval.toml`.

## Comparing grades with human reviews

When trials have reviews saved by `sift serve`, `sift report` adds a line that counts how they compare with the selected grader:

| Grade | Human reviews | Counted as |
|---|---|---|
| `pass`, `fail` or `uncertain` | All the same as the grade | agree |
| `pass` | All `fail` | disagree |
| `fail` | All `pass` | disagree |
| `uncertain` | All `pass` or all `fail` | undecided |
| `pass` or `fail` | All `uncertain` | undecided |
| `pass`, `fail` or `uncertain` | Reviewers gave different verdicts | split |
| `error` or none | Any | not compared |

`sift report --disagreements` lists the disagree, undecided and split trials with the review notes and the trial directory. Stale grades are compared too, and their rows are marked. Reviews do not change grades, pass rates or `sift gate`.

## Listing what no decision covers

`sift report <suite> --undecided` reads the saved trials and prints, per task, each tool the agent called and each file it changed that nobody has decided on, with the number of trials that show it:

```text
example-task: not decided (6 trials)
     6  tool:Edit
     2  tool:Bash
     1  file:notes.md
```

A person decides a line in `<suite>/decisions/<grader>.toml`. A behaviour is either read by a named check or ignored, and a pattern decides many at once:

```toml
[[decisions]]
behaviour = "tool:delete_order"
check = "no_delete"

[[decisions]]
behaviour = "file:src/**"
ignored = true
tasks = ["example-task"]   # optional; without it the entry applies to every task
```

- In a pattern, `**` matches anything, and `*` and `?` stay inside one path segment: `file:src/*.py` covers `src/a.py` and not `src/auth/secret.py`. Every other character is literal, so `file:app/[id]/page.tsx` names that one file.
- An entry with a misspelled key, an empty `tasks` list or an unknown task is refused. A typo never widens an entry to every task.
- sift does not work out a decision from a check's settings. A `trajectory` check that forbids `delete_order` leaves `tool:delete_order` on the list until an entry names that check.
- An entry that names a check the grader does not have is skipped, and the output warns about it. Its behaviours are back up for a decision unless another entry covers them, so one behaviour can be read by two checks, each with its own entry, and either check can be removed later.
- A trial with no `trace.jsonl`, an unreadable trace line, a truncated diff or a failed diff capture, files that a `.gitignore` or git itself kept out of the diff, or one that stopped at its timeout, shows as `incomplete record: <reason>`. No entry can cover that line. For ignored files, `sift inspect` names them; take the pattern out of the fixture's `.gitignore`, or add it to the config's `ignore_globs` when the files are not part of the answer.
- The file is separate from the grader, so editing it never makes a grade stale. The list reads no grades, and `sift gate` does not use it.
- The output ends with the entries that match no trial, and with any `ignore_globs` a config added, because files under those are never recorded. With `-t` or `-c` the unused entries are left out, since other trials may use them.

`sift serve` saves decisions too, in a second file, `<suite>/decisions/<grader>.json`. sift never writes the TOML file, and both are read together. The JSON file has one decision on each line, sorted, so a commit shows one line per decision:

```json
{"version": 1, "decisions": [
{"behaviour": "file:notes.md", "decided_at": "2026-12-24T10:15:00Z", "ignored": true, "match": "exact"},
{"behaviour": "tool:delete_order", "check": "no_delete", "decided_at": "2026-12-24T10:16:30Z", "match": "exact"}
]}
```

`match` is `exact` or `pattern`. An `exact` entry covers the one behaviour it names, wildcard characters included; a `pattern` entry is read as an entry of the TOML file is. Commit the file with the eval: git is the record of a decision that was later removed. A saved entry whose tasks have all been renamed or deleted is skipped with the same warning as one whose check is gone, and can still be removed. Run one `sift serve` on an eval at a time: two that save at the same moment can each drop the other's decision. The routes are listed under [Serving several evals](#serving-several-evals).

The list shows only what the record holds:

- A Python target always gets a `trace.jsonl`, so one that never calls `ctx.trace` reads as an agent that used no tools.
- Changed files come from `git` in the workspace. A file the agent hides from git, for example with a line in `.gitignore`, is not listed. The edit to `.gitignore` itself is, unless the pattern hides that too.
- Tool names are whatever the agent program prints.

`--json` prints the same data: `tasks` (each with `trials` and `undecided`), `unused_decisions` (`null` under `-t` or `-c`), `stale_decisions` (each skipped entry's `behaviour`, its `check`, the `tasks` it is limited to, empty for all tasks, and `gone`, which says what it names that the eval lacks, such as `check no_delete` or `task t1`), `incomplete_dirs`, `custom_ignore_globs` and `decisions_file`. `--undecided` cannot be combined with `--uncertain`, `--disagreements`, `--md` or `--by-task`.

## Serving several evals

`sift serve` takes any number of paths. Each is an eval (a folder with an `eval.toml`) or a folder whose direct children are evals. With no path it uses the current folder. It looks the paths up again on every request, so an eval added or removed while it runs needs no restart, and it starts even when it finds none.

`GET /api/evals` lists what it found:

```json
{
  "evals": [
    {
      "path": "/home/you/evals/demo",
      "name": "demo_suite",
      "task_count": 2,
      "trial_count": 3,
      "last_run_at": "2026-12-21T00:00:03Z",
      "grader": "default",
      "pass_rates": {
        "base": {"suite_pass_rate": 0.75, "pooled_pass_rate": 0.6667, "graded": 3, "trials": 3}
      },
      "error": null
    },
    {
      "path": "/home/you/evals/copy-a",
      "name": "twin",
      "task_count": null,
      "trial_count": null,
      "last_run_at": null,
      "grader": null,
      "pass_rates": null,
      "error": "Name 'twin' is shared by: /home/you/evals/copy-a, /home/you/evals/copy-b"
    }
  ]
}
```

`pass_rates` has one entry for each config slug with a saved trial, graded by `grader`: the `-g` the server was started with, or else the eval's `default_grader`. `suite_pass_rate` and `pooled_pass_rate` are the figures `summary` gives for that config, `graded` is the number of trials they are worked out from, and `trials` is all the config's trials. Both rates are `null` when no trial is graded.

The server keeps these figures between requests and reads the trials again when a `run.json` or a grade of that grader was added, removed or rewritten, which it finds out from the files' sizes and times without opening them. On an eval of 5,000 trials the first request took about 2.4 seconds and later ones under 0.1. While `sift run` is still going the rates cover only the trials saved so far, and nothing in the list says that a run is going.

An eval is addressed by the `name` in its `eval.toml`, or its folder's name when the file sets none. A folder reached by two of the paths, or through a symlink, is listed once.

An entry's `error` names a problem with that eval, and the other entries are listed all the same:

- Its `eval.toml` cannot be read. `name` is then `null` and the eval has no address.
- Another eval under the served paths has the same name. Neither can be addressed.
- Its tasks, configs or graders do not load. Its routes answer `eval_invalid`.
- A saved trial cannot be read. Its `summary`, `trials` and `undecided` routes fail, and a trial that can be read is still served by its own route.

| Route | Returns |
|---|---|
| `GET /api/evals/<name>/definition` | What the eval's files define: its tasks with `prompt`, `tags` and `has_hidden_tests`, its config names, and each grader's checks in the order they run, with `type`, `layer` and `required`. Each grader also has `outcomes`, in the order a graded verdict lists them: `name`, `kind`, `unobserved` and the names of the `checks` that observe it |
| `GET /api/evals/<name>/summary` | The report for the eval, as `sift report --json` plus `suite`, `grader` and `tasks`. Filters: `config`, `config_slug`, `batch`, `experiment`, `agent`, `since`, `until` |
| `GET /api/evals/<name>/trials` | `{"trials": [...]}`, newest first. Filters: `task`, `config`, `config_slug`, `verdict`, `status`, `batch`, `experiment`, `agent`, `since`, `until` |
| `GET /api/evals/<name>/trial/<task>/<config_slug>/<trial_id>` | One trial with its diff, output, trace, grade and reviews, and `stale`: true when the grader or the task's hidden tests changed after the grade was made |
| `POST /api/evals/<name>/trial/<task>/<config_slug>/<trial_id>/annotate` | Saves a review |
| `GET /api/evals/<name>/undecided` | The undecided list, as `sift report --undecided --json`. Filters: `task`, `config`, `config_slug`, `batch`, `experiment`, `agent`, `since`, `until`. With `decided=1`, each task also has `decided` |
| `GET /api/evals/<name>/undecided/grades` | The same list with `verdicts` on each task and each line. Same filters, and `decided=1` |
| `GET /api/evals/<name>/undecided/evidence?task=<task>&behaviour=<behaviour>` | The newest trials of the task that show the behaviour, with what each shows of it. `limit` sets how many, 5 by default and at most 50. Filters: `config`, `config_slug`, `batch`, `experiment`, `agent`, `since`, `until` |
| `GET /api/evals/<name>/decisions` | Every decision of the grader, from both files. Each has `source` (`file` for the hand-edited TOML, `saved` for the JSON file) and `stale`, true when its check is no longer in the grader or, for a saved one, when none of its tasks is in the eval any more |
| `POST /api/evals/<name>/decisions` | Saves a decision and returns it as saved |
| `POST /api/evals/<name>/decisions/coverage` | For the decision in the body, the undecided lines it would cover: `{"covered": [{"task", "behaviour", "trials"}]}`. Saves nothing |
| `POST /api/evals/<name>/decisions/remove` | Removes a saved decision |

A decision is posted as `{"behaviour": "tool:delete_order", "check": "no_delete"}` or `{"behaviour": "file:notes.md", "ignored": true}`, with `tasks` (a list of task names) to limit it. It covers that one behaviour unless the body has `"match": "pattern"`. The server refuses, with 400, what the TOML file would refuse, and also: a check the grader does not have, a grader the eval does not define, a behaviour over 4,096 characters, an exact behaviour that starts with neither `tool:` nor `file:`, and a pattern with more than eight `*` characters, which is slow to match. Saving a decision for a behaviour, match and tasks that already have one replaces it. `decisions/remove` takes `behaviour`, and `match` and `tasks` when the decision has them; it answers 404 `decision_not_found` for a decision that is only in the TOML file, which is removed by hand. All three POST routes are writes, so the [rules for writes](#requests-sift-serve-refuses) apply.

`config` takes a config's name and keeps its `name@model` variants too, as `--config` does on the command line: `config=base` keeps the trials of `base` and of `base@gpt-4o`. `config_slug` takes one slug, as trials carry it in `config_slug`, and keeps only that one: `config_slug=base` leaves `base@gpt-4o` out.

`since` and `until` take an ISO 8601 time such as `2026-12-21T09:30:00Z`, with or without fractions of a second, and UTC when it has no offset. They keep the trials started at or after `since` and before `until`, so `until` of one request can be `since` of the next.

Each item of `trials` has `record_gaps`, a list of the ways its record is incomplete: `no steps recorded`, `run stopped at its timeout`, `diff truncated`, `diff capture failed`, `files left out of the diff by a .gitignore`, `files git could not record`. These are the gaps that show without reading the trial's trace. `sift report --undecided` reads the trace and also reports an unreadable line in it and a tool call without a name.

`verdicts` in `undecided/grades` counts how the trials were graded: `pass`, `fail`, `uncertain`, `error` and `ungraded`, plus any other verdict a grade file holds, under its own name. The counts add up to `trials`. A task's `verdicts` cover all its trials and a line's cover the trials that show that behaviour, so the two can be compared: three of the four trials that call a tool failing says little when the task fails three times in four anyway.

With `decided=1` each task also has `decided`: the behaviours a decision covers, counted like the undecided ones, each with `decisions`, the entries that cover it in the form `GET decisions` gives them, `source` included. A behaviour is on one list or the other, never both. It shows how many trials a decided behaviour appears in, and how many lines one pattern took off the list: count the `decided` lines that name it.

```json
"decided": [
  {"behaviour": "file:src/a.py", "trials": 2,
   "decisions": [{"behaviour": "file:src/**", "match": "pattern", "ignored": true,
                  "decided_at": "2026-12-24T10:15:00Z", "source": "saved"}]}
]
```

```json
{
  "trials": 20,
  "verdicts": {"pass": 14, "fail": 5, "uncertain": 0, "error": 0, "ungraded": 1},
  "undecided": [
    {
      "behaviour": "tool:delete_order",
      "trials": 4,
      "verdicts": {"pass": 1, "fail": 3, "uncertain": 0, "error": 0, "ungraded": 0}
    }
  ]
}
```

`undecided/evidence` answers with `trial_count`, the number of trials that show the behaviour, and `trials`, the newest of them. Each has `config_slug`, `trial_id`, `started_at`, `verdict` and `record_gaps`. A decision plays no part, so a behaviour that is already decided can be looked at again. `behaviour` is matched exactly, spaces at either end included.

- For `tool:<name>`, a trial has `call_count` and `calls`, its first three calls of that tool. A call has `name`, `turn`, and `args_json`: the arguments as JSON text, cut at 2000 characters, with `truncated` saying whether it was cut.
- For `file:<path>`, a trial has `diff`: the first 20 lines of the file's change in `lines`, each cut at 400 characters, `truncated`, the `added` and `removed` line counts, `binary`, and `renamed_from`. A file whose type changed, such as one replaced by a symlink, is two changes in the patch, and `lines` holds one after the other. `diff` is `null` when the saved patch does not hold the file. That happens when the patch was cut off at `max_diff_bytes`: the trial's `record_gaps` then says `diff truncated`, and the counts of a file that is held cover only the part that was saved.
- For an `incomplete record: ...` line, a trial has neither.

A trial whose `grade.json` cannot be read fails `undecided/grades` and `undecided/evidence` for its eval, as it fails `trials`.

`summary`, `trials`, `trial/...` and the `undecided` routes read grades and accept `?grader=<name>`, which must be a grader the eval defines. Without it the server uses `-g`, then the eval's `default_grader`. `-g` is not checked against each eval: an eval without that grader shows every trial as `ungraded`.

Started on exactly one eval (`sift serve my-eval`, or no path inside an eval's folder), the server also serves the built-in page at `/` and the same routes without the eval's name: `/api/summary`, `/api/trials` (a bare list, not wrapped), `/api/trial/...`, `/api/definition`, `/api/undecided` and the two routes under it, and `/api/decisions` with `/api/decisions/coverage` and `/api/decisions/remove`. Whether these exist is fixed when the server starts. Started on a folder of evals, they answer 404.

An error from a `GET` or `POST` is a JSON body with a message and a `code` that does not change between versions. Any other method gets the Python standard library's 501 page.

```json
{"error": "No eval named 'missing'", "code": "eval_not_found"}
```

| Code | Status | Meaning |
|---|---|---|
| `eval_not_found` | 404 | No eval with that name under the served paths |
| `eval_name_shared` | 409 | Several evals have that name |
| `eval_invalid` | 500 | The eval's tasks, configs or graders do not load |
| `decisions_invalid` | 500 | The grader's decisions file cannot be used as written; the message names the file and the entry |
| `trial_not_found` | 404 | No saved trial at that task, config and id |
| `trial_being_graded` | 409 | A review was sent while `sift grade` is grading the trial; send it again afterwards |
| `decision_not_found` | 404 | `decisions/remove` names a decision the JSON file does not hold |
| `unknown_grader` | 400 | `?grader=` names a grader the eval does not define |
| `invalid_request` | 400 | A malformed name, body or field |
| `body_too_large` | 413 | A request body over 64 KB |
| `foreign_host`, `foreign_origin`, `remote_writes_off` | 403 | See the next section |
| `not_found` | 404 | No such route |
| `internal_error` | 500 | Anything else |

## Requests `sift serve` refuses

`sift serve` has no login, so it checks two request headers to keep other websites open in the same browser away from the saved trials.

- **Host.** Bound to a loopback address (the default, `127.0.0.1`), the server answers a request only when its `Host` header is `localhost` or a loopback IP. A page on a domain that its owner points at `127.0.0.1` is refused with 403, where it could otherwise read every prompt, diff and trace.
- **Origin.** A write (saving a review, or saving or removing a decision) needs an `Origin` header whose host and port equal the `Host` header, or it gets 403. A browser sends `Origin` on every POST, so the review page works unchanged, also behind a proxy on the same machine that passes `Host` through. A script must add the header itself:

```sh
curl -X POST http://127.0.0.1:8765/api/trial/<task>/<config>/<trial-id>/annotate \
  -H 'Origin: http://127.0.0.1:8765' \
  -H 'Content-Type: application/json' \
  -d '{"reviewer": "sam", "verdict": "pass", "notes": ""}'
```

With `--host` set to a non-loopback address, such as `0.0.0.0`, the `Host` check is off: anyone who can reach the port can read the trials, and the `Origin` rule alone does not stop a page that points its own domain at that address. Such a server is therefore read-only: every write gets 403 with the code `remote_writes_off`, and the server says so when it starts. `--allow-remote-writes` turns writes back on, for anyone who can reach the port; the `Origin` rule still applies.

## What `sift gate` checks

`sift gate` checks one config, the one named by `-c`. Without `-c` it takes the only config with saved trials, or, when several have them, the eval's `default_config`. When several have trials and `default_config` is not one of them, it exits 2 with a message on stderr and nothing on stdout. It exits 0 only when all of these hold:

- Every task has at least `--min-trials` graded trials (default 1).
- No grade is `error`.
- Infra errors, uncertain grades, ungraded trials and stale grades are each within `--max-infra-errors`, `--allow-uncertain`, `--allow-ungraded` and `--allow-stale` (all default 0).
- The suite pass rate is at least `--min-pass-rate`, and `pass^k` at least `--min-pass-all-k`, when set.
- With `--baseline` (another config's name, or a saved `sift report --json` file), the pass rate has not dropped by more than `--max-regression` (default 0.05).
