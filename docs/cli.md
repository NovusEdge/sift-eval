# CLI reference

Run `sift <command> --help` for every flag. `--runs-dir DIR` is accepted by every command that reads or writes trials. `sift --version` prints the installed version, followed by the commit when sift was installed from git.

| Command | Does |
|---|---|
| `sift init [dir] [--template coding-agent\|python-agent] [--agent NAME] [--force]` | Scaffold a suite, named after its folder. `--agent claude\|codex\|pi\|opencode`, repeatable, also writes `runners/run-NAME.py` and `configs/NAME.toml`, and makes the first one the default config. Coding-agent template only. Also writes `AGENTS.md`, the text of `sift guide`; an `AGENTS.md` that sift did not write is never overwritten, and neither is an `intent.md` |
| `sift runner add NAME <eval-dir> [--force]` | Write the same two files into an existing eval. Exits 2 if either exists and `--force` is not given |
| `sift runner list` | The bundled runners |
| `sift run <suite> [-c CONFIG] [-t TASK] [-m MODEL] [-n N] [-j JOBS] [-g [GRADER]] [--experiment NAME] [--name NAME] [--max-cost-usd USD] [--json]` | Run trials until each task and config has `N`, optionally grading each one. `--max-cost-usd` starts no trial that could bring this call above that [cost](design.md#cost-limits). `--experiment` saves a name on every trial the call starts, and `N` then counts only trials with that name. `--name` labels this call's [batch](design.md#batch-names) |
| `sift grade <suite> [-g GRADER] [-c CONFIG] [-t TASK] [--regrade] [--all-checks] [-j JOBS] [--json]` | Grade saved trials; `--regrade` replaces existing grades; `--all-checks` also runs judge checks on trials a required check already failed |
| `sift rounds <suite> [-g GRADER] [--batch ID] [--judge] [--all] [--round N] [--json]` | Grade one batch's trials (default: the newest) under each stored version of the grader, the newest five unless `--all` (`--round` takes one, by the number its line starts with), beside their current grades. The eval's confirmed [known runs](reference.md#known-runs) are graded under each version too, and each round says which it gets wrong. A round is one change, so going back to an earlier text is a round of its own that reuses the earlier grades. A version is what the grader, its check scripts and a task's hidden tests were when a batch started or a proposal was accepted. Judge checks cost a model call for each trial or known run and version, so they run only with `--judge`; without it the command says how many calls that would be. A version that was rebuilt from a proposal, or that holds no copy of a script, is graded with today's files and marked approximate |
| `sift report <suite> [-g GRADER] [--by-task] [--k K] [--uncertain] [--disagreements] [--undecided] [--ready] [--batch ID] [--experiment NAME] [--agent ID] [--compare per-task\|pooled\|none] [--json\|--md]` | Pass rates with a 95% interval, whether each pair of configs can be [told apart](design.md#intervals-and-comparisons), `pass@k` and `pass^k`, cost per successful task, p50/p95 duration, agreement with human reviews |
| `sift selfcheck <suite> [-c CONFIG] [-g GRADER] [-t TASK] [--json]` | Grade, for each task, a trial in which the agent did nothing, and exit 1 unless every task fails it. A task that passes has checks that hold before any work is done, so it measures nothing. Do the same with a trial in which the agent only [deleted the tests](reference.md#known-runs). Also grade the eval's [known runs](reference.md#known-runs), and exit 1 when one gets a wrong answer. The answers are kept in the runs folder for [`sift report --ready`](#telling-when-an-eval-is-ready). No agent is started, no trial is saved, and judge checks are skipped as in `sift grade`. The checks run in `CONFIG`'s sandbox, and a warning on stderr (`warnings` with `--json`) names each check that sets `use_sandbox = false` and so runs outside it |
| `sift known add <suite> <name> (--trial DIR \| --patch FILE -t TASK [-c CONFIG]) --why TEXT [--verdict pass\|fail] [--check NAME=ANSWER] [-g GRADER] [--suggest]` | Keep a saved trial, or one made from a patch, as a [known run](reference.md#known-runs) that `sift selfcheck` grades. Needs a `--verdict` or a `--check`. With `--suggest` it fails nothing until a person confirms it |
| `sift reparse <suite> [-t TASK] [-c CONFIG] [--dry-run] [--json]` | Write the saved trials' `trace.jsonl` and usage again from `stdout.txt` with the current parser. A trial that comes out different keeps its old trace as `trace.jsonl.before-reparse` and its grades become stale; run `sift grade --regrade` after. `--dry-run` says which trials would change and writes nothing |
| `sift validate <suite> [--json]` | Report every problem in the eval's files without starting a trial, and exit 1 if any is an error. Each file is loaded on its own, so one bad file does not hide the next |
| `sift guide` | Print how an agent uses sift: whose files are whose, the order of work, exit codes, and what makes a result believable. `sift init` leaves the same text in the new folder as `AGENTS.md` |
| `sift gate <suite> [--min-pass-rate R] [--min-trials N] [--baseline FILE] [--max-regression R] [--json] ...` | Exit 1 if a CI threshold is not met |
| `sift inspect <trial_dir> [--grader GRADER] [--json]` | Print one trial and its grades |
| `sift compare <suite> --config-a A --config-b B [--provider vertex\|ollama\|system_one] ...` | Pairwise A/B judging, run in both orders, by a judge model over saved trials; no agent runs. The judge is served by Ollama on this machine unless `--provider` says otherwise. Exits 1 when no pair was judged |
| `sift serve [path ...] [--no-remembered] [--host HOST] [--port PORT] [-g GRADER] [--allow-remote-writes]` | Local web UI and JSON API for diffs, traces and human review. A path is an eval or a folder of evals, and the [remembered folders](#remembered-folders) are served beside them; [api.md](api.md) lists the routes. Needs `fastapi`, `uvicorn` and `platformdirs`, which are installed with sift; an install with `--no-deps` exits 2 and names them |
| `sift folders [--json]`, `sift folders add PATH`, `sift folders remove PATH` | List, add to and take from the [remembered folders](#remembered-folders) |
| `sift mcp [path ...] [--no-remembered]` | [Give an agent sift's tools](#connecting-an-agent), over the Model Context Protocol on stdin and stdout. A path is an eval or a folder of evals. The [remembered folders](#remembered-folders) are served too, read when the server starts, the current folder by the same rule as for `sift serve`, and [what a running `sift serve` serves](#connecting-an-agent). Needs `fastmcp`, which is installed with sift; an install with `--no-deps` exits 2 and names it |
| `sift wait [path ...] [--session ID] [--no-remembered]` | [Return when you have written to an agent](#an-agent-that-has-nothing-to-do): block until a request or a comment waits for the `sift mcp` session `ID`, print one line and exit 0. For an agent that a finished background command wakes. Exits 1 when that session has ended |
| `sift agent [program\|off] [--model M] [--command LINE] [--env NAME=VALUE]` | Choose [the agent that `sift serve` starts itself](#the-agent-that-sift-starts) when you write in the UI and no agent takes it: `opencode`, `claude` or `codex`, or another program with its own command line. With no program, shows the choice |
| `sift connect [program ...] [--evals PATH]` | [Register `sift mcp`](#connecting-an-agent) with Claude Code, Codex and opencode for every project, through each program's own command, and remember the current folder's evals. A program is `claude`, `codex` or `opencode`; with none it is each one on `PATH`. Exits 1 when a program refused |
| `sift update [--check] [--from SOURCE] [--json]` | [Update the installed sift](#the-installed-sift) to the published build of `main`. No eval is touched |
| `sift info [--json]` | Show how the [installed sift](#the-installed-sift) was installed |

With `rich` and `rich-argparse` installed, as they are by default, the plain `report` tables, `gate` results, the grades in `inspect`, `--help`, and the progress bar and summary line of `run` are styled on a terminal. Piped, `--json` and `--md` output are unchanged.

## JSON output

`run`, `grade`, `report`, `selfcheck`, `gate`, `inspect`, `compare`, `reparse` and `validate` take `--json` and print one JSON object on stdout. Exit codes are the same as without it. Warnings stay on stderr. When the command cannot run, stdout holds one object, `{"error": {"kind": "...", "message": "..."}}`, and stderr one line, `sift <command>: <message>`.

| Command | Keys |
|---|---|
| `run --json` | `batch_id` (the id saved on every trial this call started), `batch_name` (or `null`), `warnings` (what holds for the whole call, such as hidden tests an unsandboxed agent can read, workspaces created next to the eval, trials that wrote outside their workspace, trials cut off at the model's output token limit, or checks that set `use_sandbox = false` under a config with a sandbox; also printed on stderr), `experiment`, `executed`, `ok`, `agent_error`, `infra_error`, `graded`, `not_started` (trials `--max-cost-usd` left no room for), and `trials`: a list of `dir`, `task`, `config`, `status` |
| `grade --json` | `warnings` (the checks that set `use_sandbox = false` under a config with a sandbox, and what could not be checked in full because a trial's config is gone from the eval; also printed on stderr), `graded`, `current`, `stale`, `infra_skipped`, and `grades`: a list of `dir`, `verdict` for every trial it looked at, including grades that were already current or stale. Trials counted in `infra_skipped` are not listed |
| `selfcheck --json` | `ok` (every task failed the trial in which nothing changed and the one in which only the tests were deleted, and every known run that is not only suggested got the right answer), `config`, `grader`, `warnings` (the checks that set `use_sandbox = false` under a config with a sandbox), `tasks`: a list of `task`, `verdict` (`fail` is the good one; `null` when the trial could not be graded, with the reason in `error`) and `checks` (check name to its verdict), `tests_deleted`: the same for the trials in which only the tests were deleted, without the tasks that have none, `known`: a list of `task`, `name`, `why`, `suggested`, `expected`, `verdict`, `checks` and `wrong` (what the grader got wrong, empty when it is right), and `without_known_good`: the tasks for which no known run has to pass |
| `reparse --json` | `dry_run`, `parser_revision`, `counts` (`rewritten`, `unchanged`, `skipped`) and `trials`, each with `task`, `config_slug`, `trial_id`, `result`, and `reason` for a skipped one or `events_before`, `events_after` and `kept_as` for the others |
| `gate --json` | `passed`, `config`, `reasons`. Printed on stdout for a failure too; without `--json` a failure goes to stderr |
| `report --json` | Per config, next to the rates: `agent_env` (a list of `names` and `trials`: how many trials started with each set of agent-program variables), `cost_runs` (`reported` and `total`: how many of the trials that ran reported a cost, so a missing `cpst_usd` can be told from a free run), `agents` (agent id to `program`, `version`, `model`, `trials`), `batches` and `experiments` (id or name to a trial count), `agent_settings` (`user` or `isolated` to a trial count, see [Agent settings](design.md#agent-settings)), and `hidden_tests_in_reach` (how many trials of tasks with hidden tests ran without a sandbox, where the agent could open them). Trials with no batch, no experiment or no reported settings are counted under `untracked`. At the top level, `batch_names` maps the id of each named batch in the report to its name; the text report lists the same names above its table. `inspect --json` has `batch_name`. `checks` maps each check to its `layer`, `ran`, `fail`, `uncertain` and `error` trial counts, `failed_trials`, and to `tasks` with the same five counts per task. `fail` counts every trial the check failed, and `failed_trials` those of them that were graded fail: a trial graded error can hold a failed check, so only `failed_trials` gives the check's share of the failed trials. A check that ran after a required check had already failed the trial is left out of `checks`; the pass shares under `layers` include it. `pass_interval` (`low`, `high`, `level`) is the exact interval for `pooled_pass_rate`, or `null` with no graded trial. At the top level, `all_passed` is true when at least one trial passed and none was graded fail, uncertain or error, and `comparisons` has one item per pair of configs: `a`, `b`, `method` (the `--compare` mode), `p_value`, `separated` (p below 0.05), `better` (a config, or `null` when not separated), and the counts used, `tasks_compared`, `a_higher` and `b_higher` for `per-task` or `a_pass`, `a_not_pass`, `b_pass` and `b_not_pass` for `pooled`. It is empty with one config or `--compare none` |
| `inspect --json` | `run` (the contents of `run.json` plus `agent_id`), `trace` (every event, where the text form shows the first 30), `grades` keyed by grader |
| `validate --json` | `ok` (false when any problem is an error) and `problems`: a list of `severity` (`error` or `warning`), `file` (relative to the eval folder) and `message` |

A `dir` from `run --json` is the argument `inspect` takes:

```bash
sift run evals -n 3 -g --json | jq -r '.trials[] | select(.status != "ok") | .dir'
```

## What `sift serve` prints

On a terminal, `sift serve` shows a panel with the address as a link and one row for each eval: its name, folder, tasks, configs and the pass rate of its newest finished batch. Below the panel, a footer follows the server until Ctrl-C:

- the connected agents;
- the open requests and the proposals you have not answered;
- a running batch and its progress;
- the last 8 events, such as an agent that connected or a proposal that arrived.

A dumb terminal (`TERM=dumb`) gets the panel without the footer. When the output is piped or redirected, or rich is not installed, `sift serve` prints plain lines only: `sift serve listening on <url>` and any warning.

## Remembered folders

`sift serve` and `sift mcp` also serve every folder you told sift to remember, so the evals of several projects open together without naming them each time. The "New eval" form of the web UI adds to the same list.

```sh
sift folders add ~/work/shop/evals
sift folders
sift folders remove ~/work/shop/evals
```

| `sift serve` or `sift mcp` with | Remembered folders | Serves |
|---|---|---|
| no path | none | the current folder |
| no path, in an eval or a folder of evals | some | the current folder, then the folders, each once |
| no path, elsewhere | some | those folders only |
| paths | some | the paths, then the folders, each once |
| `--no-remembered` | ignored | the paths, or else the current folder |

A remembered folder that is not there is skipped with a warning and stays in the list. A server started on one eval keeps the routes without the eval's name when folders are served beside it. Two evals with one name cannot be addressed, also when one of them is in a remembered folder.

`add` takes an existing folder that sift can list and that is neither an eval nor inside one. A relative path is taken from the current folder. The list is `folders.json` in sift's [configuration folder](api.md#ui-settings), a JSON list of absolute paths. A file that is something else is read as an empty list, with a warning, and is not written over.

## Exit codes

| Code | Meaning |
|---|---|
| 0 | The command ran. Where it answers a question, the answer is yes |
| 1 | The command ran and the answer is no: `sift gate` missed a threshold, `sift validate` found an error, `sift selfcheck` found a task that does not fail a run that changes nothing or only deletes the tests, or a known run graded wrongly, `sift run` had a trial with an infra error, `sift compare` found no trials to pair or the judge answered for no pair, `sift update --check` found a different build published |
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

### Stopping a command

Ctrl-C, SIGTERM or SIGHUP stops `sift run`, `sift grade` and `sift selfcheck`. No queued trial or check starts. The agents and checks that are running get SIGTERM and 5 seconds to end, and SIGKILL after that. sift then prints `sift run: stopped by SIGINT` on stderr and ends by the same signal, which a shell reports as 130, 143 or 129. With `--json`, nothing is printed on stdout.

Finished trials are kept. A trial that was stopped has no `run.json` and does not count as a failure, so the same `sift run` command later runs only what is missing.

A second signal, sent at least a second after the first, kills the running commands at once. A sandbox wrapper may then leave its container behind.

SIGKILL gives sift no chance to stop anything: its agents go on until they end by themselves. On Windows, Ctrl-C and Ctrl-Break do what is described here, and ending the process from outside is like SIGKILL.

## The installed sift

`sift update` and `sift info` act on the sift that is installed, not on an eval. No other `sift` command checks for a published build.

`sift update` reads `latest.json`, which names the wheel built from a commit on `main`, and compares that commit with the installed one. When they differ it downloads the wheel, checks its SHA-256 and installs it with `uv tool install` into the folders the install is in, then runs the new `sift --version`. An install that did not come from such a wheel, such as a git install, counts as different even at the same commit. The comparison cannot tell which of two builds is older. `--from` reads another `latest.json`, a file or a URL.

The extras of the install are kept, and so are packages added with `--with` by name and version. Any other added requirement, such as a URL or a path, stops the update with exit 2.

Other ways to install:

- From source: `uv tool install "git+https://github.com/NovusEdge/sift-eval"`. That build has no web UI, so `sift serve` shows its plain built-in page.
- Core only, with no runtime dependencies: `uv pip install --no-deps "git+https://github.com/NovusEdge/sift-eval"`. It runs, grades and reports with plain text and has no `sift serve`.
- With ATIF trajectories, on Python 3.12 or later: `uv tool install "sift-eval[trajectory] @ git+https://github.com/NovusEdge/sift-eval"`. The extra saves each trial as `trajectory.atif.jsonl` with the session id, model, token counts, steps and subagents. See [design.md](design.md#the-core-has-no-runtime-dependencies).

The installer has been run on Linux and Windows, and not yet on macOS.

The newest build can also be installed by piping the installer into Python, on Linux and macOS or in PowerShell:

```sh
curl -LsSf https://raw.githubusercontent.com/NovusEdge/sift-eval/main/src/sift_eval/install.py | python3 -I -
```

```powershell
irm https://raw.githubusercontent.com/NovusEdge/sift-eval/main/src/sift_eval/install.py | python -I -
```

| Command | Exit 0 | Exit 1 | Exit 2 |
|---|---|---|---|
| `sift update --check` | The installed build is the published one | A different build is published | `latest.json` could not be read |
| `sift update` | Updated, already current, or on Windows the update was started | | No network, a hash that differs, `uv` not found or failed, or an install that is not a uv tool |

`--check` changes nothing and works for every install. An install that is not a uv tool, such as an editable checkout, is never changed: the message gives the command that installs the newest build.

On Windows, uv cannot replace a sift that is running. `sift update` downloads and checks the wheel, starts a PowerShell process that runs uv after sift has ended, and exits 0. The line it prints names the log file, `update.log`, whose last line is uv's exit code. Nothing is verified at that point, because a running sift cannot see its replacement: run `sift --version` to confirm, and do not start other sift commands until the log has the exit code.

`sift update --json` prints `installed` and `latest` (each with `version` and `commit`), `update_available`, `updated` and `scheduled`. `scheduled` is true when the install was left to the process above; `updated` is then false, and the object also has `log`, the path of the log file. In every other case `scheduled` is false and there is no `log`.

`sift info` reads no network. `--json` prints:

| Key | Value |
|---|---|
| `version` | The installed version |
| `commit` | The installed commit, or `null` when none is recorded |
| `install_dir` | The Python environment sift runs from |
| `managed_by` | `uv-tool`, `editable` or `other` |
| `extras` | The extras of a uv tool install, or an empty list |
| `has_ui` | Whether the package carries the built web UI |
| `uv` | The `uv` that `sift update` would call, or `null` |

## Checking an eval's files

`sift validate <suite>` reads the eval's files and runs nothing: no check's command, no runner, and no saved trial is read. Run it after writing or changing an eval and before the first `sift run`.

| Severity | Problem |
|---|---|
| error | A file that does not parse |
| error | A key in `eval.toml` or a config file that sift does not read, with the nearest key it does read. Loading ignores such a key, so a misspelt `sandbox` would run the agent with no sandbox |
| error | A key a check does not read, a key at the top of a grader that sift does not read, an outcome no check observes, and whatever else stops a grader loading |
| error | A check type sift does not have, with the nearest one it has |
| error | A check that cannot run as written: `cmd` or `framework` missing, a regex that does not compile, or a grader with no checks |
| error | A `diff_guard` check with `extra_patterns`, `allow_patterns` or `text_paths` and no `anti_cheat`, since these are read only with `anti_cheat = true`. `anti_cheat = false` switches them off without an error |
| error | A `decision_model` check whose `state_fields` name something no judge is shown, or name `intent` when `intent.md` has no text for a task |
| error | A key of the wrong type, such as a string where a list belongs, or a `trace_parser` sift does not have |
| error | An eval with no task and no `workspace` in `eval.toml` |
| error | Two tasks, configs or graders with one name |
| error | `default_config` or `default_grader` that names nothing |
| error | A task's workspace folder, workspace ref or overlay folder that is not there |
| error | A config's runner or sandbox, or an `exec` check's script, that is given as a path and is not there, not a file or not executable. A bare program name is looked up when it runs and is not checked |
| error | A `known.toml` that does not load, has no `run.json` beside it, or names a task, grader or check the eval does not have |
| warning | An eval with no task yet that names a `workspace`: an agent can propose the first |
| warning | A task with no workspace under a check of the default grader that needs one |
| warning | A task key that looks like a misspelt `overlay`, `workspace`, `immutable_paths` or `prompt` |
| warning | A decision that names a check or task the eval does not have |
| warning | A decisions file for a grader the eval does not have |
| warning | A task with an overlay, a config with no sandbox, and a default grader with no `overlay_guard` check |
| warning | The eval folder lies inside a task's workspace folder, so every copy of the workspace holds the eval's files |
| warning | A `##` heading in `intent.md` that names no task, with the nearest task name, or two sections for one task |
| warning | A task's name in `intent.md` under another kind of heading (`#`, `###`, or a line underlined with `=` or `-`), which starts no section for the task |
| warning | A code block in `intent.md` that is never closed, an `intent.md` that is not UTF-8 text, or one named `Intent.md`, which Linux does not find |

A clean result means the files are consistent, not that the eval measures anything. It does not start the runner, so a config with no `runner` and a script passed as an argument (`python3 ../check.py`) are not looked at. `sift selfcheck` is the next step: it runs the checks on a trial in which the agent did nothing, and on the known runs.

Other keys in a task file that sift does not read are kept for the runner and are not reported. What needs the whole eval (the defaults, decisions, `intent.md`, the warnings about hidden tests and workspaces) is checked whenever the eval loads. A file that does not load hides those, so fix it and run the command again.

Exit code 0 means no error; warnings do not change it. 1 means at least one error. 2 means the folder has no `eval.toml`.

## Comparing grades with human reviews

When trials have reviews saved by `sift serve`, `sift report` adds a line that counts how they compare with the selected grader:

| Grade | Human reviews | Counted as |
|---|---|---|
| `pass`, `fail` or `uncertain` | All agree with the grade | agree |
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

You decide each line in `<suite>/decisions/<grader>.toml`. A behaviour is either read by a named check or ignored, and a pattern decides many at once:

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
- sift rejects an entry with a misspelled key, an empty `tasks` list or an unknown task. A typo never widens an entry to every task.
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

`match` is `exact` or `pattern`. An `exact` entry covers the one behaviour it names, wildcard characters included; a `pattern` entry is read as an entry of the TOML file is. Commit the file with the eval: git is the record of a decision that was later removed. A saved entry whose tasks have all been renamed or deleted is skipped with the same warning as one whose check is gone, and can still be removed. Run one `sift serve` on an eval at a time: two that save at the same moment can each drop the other's decision. The routes are listed in [api.md](api.md#routes).

The list shows only what the record holds:

- A Python target always gets a `trace.jsonl`, so one that never calls `ctx.trace` reads as an agent that used no tools.
- Changed files come from `git` in the workspace. A file the agent hides from git, for example with a line in `.gitignore`, is not listed. The edit to `.gitignore` itself is, unless the pattern hides that too.
- Tool names are whatever the agent program prints.

`--json` prints the same data: `tasks` (each with `trials` and `undecided`), `unused_decisions` (`null` under `-t` or `-c`), `stale_decisions` (each skipped entry's `behaviour`, its `check`, the `tasks` it is limited to, empty for all tasks, and `gone`, which says what it names that the eval lacks, such as `check no_delete` or `task t1`), `incomplete_dirs`, `custom_ignore_globs` and `decisions_file`. `--undecided` cannot be combined with `--uncertain`, `--disagreements`, `--md` or `--by-task`.

## Telling when an eval is ready

`sift report <suite> --ready` says for each task and config whether the eval is good enough to stop changing it. It takes `-t`, `-c`, `-g` and `--json`, and runs no check:

```text
fix-login / haiku: ready. At most 12% of further trials would show something undecided (30 trials, round 1)
add-search / haiku: not ready
  - too few trials: 8 of the 30 its newest batch needs
  - nobody has decided on tool:WebFetch (2)

1 of 2 ready, by grader default.
```

A task and config is ready when all of these hold:

- Its newest batch finished, and since it started nobody changed what the grader's checks read, the decisions, the config, or the task's prompt or workspace. The workspace is compared last, when nothing else is missing. A batch run by a sift older than this command cannot tell, and says so.
- That batch has at least `trials` trials, from [`[ready]`](reference.md#evaltoml) in `eval.toml`.
- Each tool called and file changed in it is [decided on](#listing-what-no-decision-covers), and no trial's record is incomplete.
- Its trials are graded by the grader as it is now, and at most the share `max_unknown` of them is `uncertain` or `error`.
- The last `sift selfcheck` was of the grader and the [known runs](reference.md#known-runs) as they are now. The trial that changes nothing and the one that only deletes the tests failed, no confirmed known run got a wrong answer, and at least one of them has to pass.

A change inside the runner script, or a new version of the agent program or its model, is not noticed. Run a fresh batch after one.

For a fresh batch, run `sift run` with `-n 30` and a new `--experiment` name: without one, `-n` counts the trials there are.

The percentage follows from the number of trials and the round, which is how many batches of at least `trials` trials this task and config have had. Followed from the first batch on, the rule stops with a higher share than it prints in at most 5% of cases. [formalism.md](formalism.md#6-refinement-and-the-loop) has the calculation and what it assumes. It does not say how often a verdict is wrong.

The exit code is 0 either way. In the JSON, `pairs` has for each task and config `ready`, `missing` (each with `what`, a fixed name, and `says`), `batch_id`, `trials`, `round` and `undecided_bound`, which is `null` while something is missing.

## Connecting an agent

`sift mcp` lets a coding agent read an eval's results and propose changes to its graders. One command connects the agents you have:

```bash
cd /path/to/evals
sift connect
```

`sift connect` does two things:

- It [remembers](#remembered-folders) the current folder when that holds evals. `--evals PATH` names another folder.
- It registers `sift mcp` with Claude Code, Codex and opencode, whichever are on your `PATH`, for every project. `sift connect claude` registers with the ones you name.

It asks each program through that program's own command, and writes none of their configuration files itself. A session of the program that is already open gets the tools when it is started again. The command exits 1 when a program refused, and says which on stderr.

The agent then has the evals of every remembered folder, in whichever project it is started. It also has what a running `sift serve` of the same user account serves, such as an eval named only on that command line, from a few seconds after the server starts until it stops. `--no-remembered` leaves both out. Clients start their servers from different folders, so do not count on the current one: remember the folder, name it, or serve it.

To register by hand, or to give an agent some evals only:

```bash
claude mcp add --scope user sift -- sift mcp
codex mcp add sift -- sift mcp
opencode mcp add sift -- sift mcp
claude mcp add sift -- sift mcp --no-remembered /path/to/evals
```

`--scope user` is what gives Claude Code the server in every project.

| Tool | Does |
|---|---|
| `list_evals` | The evals served, with their pass rates |
| `read_eval` | Tasks, configs, intent, proposals, each grader's checks and file text, the eval's `workspace`, and the [canvas](api.md#canvas) with each card's `state` |
| `read_report` | Rates, counts, failed checks and tasks passed per config, or one config in full. Where grades are stale, `stale_note` says how many, that the figures show checks as those grades have them, and which of the checks the grader no longer has |
| `list_trials` | Saved trials by task, config, verdict, status or batch, newest first, in pages. Each has `stale`, for a grade made before the grader or the task changed, and `checks_not_passed`, every counted check that did not pass, where `reason` names one |
| `read_trial` | One trial's record and check results. The prompt its agent was given, the diff, trace, output and check logs come in parts. The prompt is the one saved with the trial, which the eval's task can differ from by now |
| `list_unchecked` | Behaviours no check or decision covers. With a behaviour named, the trials that show it |
| `list_check_types` | What each check type looks at, its settings, and whether a proposal with one comes with a preview |
| `read_requests` | The user's [requests](reference.md#requests) that nobody has answered. `yours` is false for one that another connected agent holds or was chosen for, which this agent cannot answer. With `wait`, returns when a new one comes for this agent. With one for this agent, `earlier` holds the last six requests that were answered and their answers, so that a request that goes on from one can be understood by an agent that was not there for it. With none for this agent, `when_idle` gives the [`sift wait` command](#an-agent-that-has-nothing-to-do) that ends when the user writes |
| `close_request` | Ends a request that needs no change, with a reason for the user. After proposals that answer only some of its canvas cards, it marks the rest as not done |
| `propose_change` | A new [proposal](reference.md#proposals), or a new revision of one. It needs a short `title` and a `reason`. With `cards`, as the other two propose tools take it, it names the canvas cards it answers. With `request_id`, it answers a request. It can carry the user's `sentence` and up to 10 `examples`: trials with the answer each should get. With `new_intent`, it also changes `intent.md`, and the user accepts or rejects both files together. A revision names the user's comments it deals with under `resolves`, each with a line on how. The reply says which examples the check gets wrong, how many trials of each task it fails, and the verdicts that would change |
| `read_hidden_tests` | The files in a task's `overlay`, each with its text and the `sha256` that a change of it names |
| `propose_hidden_tests` | A proposal to add or change [hidden tests](reference.md#proposed-hidden-tests) of one task. It takes `files`, and otherwise what `propose_change` takes. The user has to allow a try before they can accept it |
| `propose_task` | A proposal of a [new task](reference.md#proposed-tasks): `name`, `prompt`, `workspace`, `reference_patch`, optional hidden tests under `files` and a `grader`. The user has to allow a try, and can accept it only when doing nothing fails the task and the patch passes it |
| `read_proposal` | Its state, preview and comments, with the numbers of the comments that are still open. `yours` is false for a comment that is for another connected agent, which this agent cannot resolve. With `wait`, returns when the user answers |
| `reply_to_proposal` | Adds a comment, which can also resolve comments of the user, or withdraws the proposal |
| `try_on_examples` | Runs the checks that have no preview on the examples, on trials sift picked, and on the [known runs](reference.md#known-runs) that no preview can tell about, once the user has allowed it for this revision. No saved grade changes |
| `regrade` | Grades the saved trials again with an accepted grader, and reports the verdicts that changed |

No tool accepts a proposal, starts a trial, or changes a file of the eval other than those in `proposals/` and `requests/`. A grader's checks can run commands. `regrade` runs those of an accepted grader, and `try_on_examples` those of a proposal that the user allowed to be tried.

You read and answer proposals on the Threads screen of `sift serve`. A new request or answer reaches the agent with the result of its next call to any of these tools.

### The agent that sift starts

sift gives an agent what you wrote with the result of a call, and cannot make an agent call. A session you left open and idle therefore never sees your message. So choose an agent once, and `sift serve` starts it itself:

```bash
sift agent opencode --model nebius/deepseek-ai/DeepSeek-V4.1-Flash-1017
sift agent            # shows the choice
sift agent off
```

From then on a request, or what you say about a proposal, that no agent takes starts that program for one turn, on the machine that runs `sift serve`. It reads what waits, answers and exits, and you see its calls and its answer on the page as you do for any agent. No session has to be open, and nothing runs or is spent while you write nothing. The choice is kept in `agent.json` in sift's [configuration folder](api.md#ui-settings) and is read each second, so it takes effect without a restart.

- **Only sift's tools.** The program is started in an empty folder with `sift mcp` for that one eval, and with its own tools for commands and files turned off where it has a switch for that.
- **One turn for a message.** An agent that exits and leaves a message unanswered is not started for it again; the page says why, with the program's last line of error output. What you write next, or another choice of agent, starts a turn again. A turn is stopped after 15 minutes.
- **A connected agent comes first.** With an agent of your own connected to the eval, sift waits 30 seconds for it to take the message; with none, 2 seconds.
- **Not on a server that takes no writes**, which is one bound to another address than loopback without `--allow-remote-writes`.

sift has the command for three programs. Each uses your own login for that program, and the model name is the one the program itself takes:

| Program | What sift runs | Seen working |
|---|---|---|
| `opencode` | `opencode run`, with sift's server and a permission rule that denies every other tool, in `OPENCODE_CONFIG_CONTENT` | 2026-12-26, opencode 1.18.33 on DeepSeek V4.1 Flash |
| `claude` | `claude -p --tools "" --strict-mcp-config --mcp-config … --allowedTools mcp__sift` | Not yet run for real |
| `codex` | `codex exec --sandbox read-only`, with sift's server and `approval_policy="never"` given by `-c` | Not yet run for real |

For any other program, give its own command line for one turn. `{prompt}` is replaced by what sift asks of the agent, and `{sift}` by the command of sift's server for the eval:

```bash
sift agent pi --command "pi -p --no-builtin-tools --tools 'mcp__sift__*' {prompt}"
```

A program that takes no server on its command line, as pi, has to know sift's from its own configuration (`pi mcp add sift -- sift mcp`), and then finds the evals of your remembered folders. `--env NAME=VALUE` sets a variable for the agent, for example a configuration folder of its own; it is saved as plain text, so a key belongs in the environment that `sift serve` is started in.

### An agent that has nothing to do

An agent of your own that has answered everything and ended its turn makes no call, so your next message waits for it, and the page says so: "Claude Code gets it with its next call, and has made none for 18 min". With [an agent that sift starts](#the-agent-that-sift-starts) that wait ends after 30 seconds. Without one, it lasts until you prompt the agent.

`sift wait` closes that gap for an agent that a finished command can wake, as Claude Code is by one it started in the background:

```bash
sift wait --session ID --no-remembered /path/to/evals
```

It blocks until something waits for that session, a request or what you said about a proposal, prints one line and exits 0. It hands nothing over: the message still comes with the agent's next call. When `read_requests` finds nothing for the agent, its answer gives this command under `when_idle` with the session's id and folders filled in, and tells the agent to run it in the background and end its turn. No model turn runs while you write nothing. The command exits 1 once that session has been gone for 90 seconds. Without `--session` it ends on what any agent would be given.

An agent without such a tool calls `read_requests` with `wait`, which holds the call open for up to 45 seconds at a time.

### An agent that repeats a call

An agent that repeats one call pays for reading the same result each time, so sift stops giving it:

- From the 5th time in a row that a call returns the same result, the answer is one short line in place of the result, under `left_out`. It says that repeating the call changes nothing, and that each request the agent holds has to be answered or closed.
- The tool still runs, so a result that differs is given in full at once. So is the same call after any other call.
- At the 20th time, sift takes each request the agent holds back from it. The request is asked again, another agent gets it, and this one is not given it a second time. It can still answer it with `propose_change`.

Calls that sift asked the agent to repeat are not counted: one with `wait`, and `regrade` or `try_on_examples` while something remains. A held request [records the same](reference.md#requests) for you to see. A call that fails the same way each time is counted there too, and its error is given as it is.

Codex asks before each `regrade`, and `codex exec` refuses it, until `~/.codex/config.toml` allows it:

```toml
[mcp_servers.sift.tools.regrade]
approval_mode = "approve"
```

Some clients start a server with only a few of your environment variables. `regrade` and `try_on_examples` refuse to start when a `decision_model` check names a variable the server lacks. They cannot tell for a `command` check, so give the server what your checks need: `claude mcp add` and `codex mcp add` both take `--env NAME=value`.

An agent under test must not have these tools, because it could read the graders and earlier trials. `sift mcp` exits 2 when it is started inside a trial's workspace or saved folder, and `sift run` warns about a trial whose agent had a server named `sift` or called one of the tools. Neither stops an agent that starts the server from another folder.

## What `sift gate` checks

`sift gate` checks one config, the one named by `-c`. Without `-c` it takes the only config with saved trials, or, when several have them, the eval's `default_config`. When several have trials and `default_config` is not one of them, it exits 2 with a message on stderr and nothing on stdout. It exits 0 only when all of these hold:

- Every task has at least `--min-trials` graded trials (default 1).
- No grade is `error`.
- Infra errors, uncertain grades, ungraded trials and stale grades are each within `--max-infra-errors`, `--allow-uncertain`, `--allow-ungraded` and `--allow-stale` (all default 0).
- With `--require-sandbox`, no trial of a task with hidden tests ran without a sandbox. It cannot tell a sandbox wrapper that leaves the disk in view. [design.md](design.md#a-workspace-is-rebuilt-from-the-baseline-never-kept) has the rest of what guards hidden tests.
- The suite pass rate is at least `--min-pass-rate`, and `pass^k` at least `--min-pass-all-k`, when set.
- With `--baseline` (another config's name, or a saved `sift report --json` file), the pass rate has not dropped by more than `--max-regression` (default 0.05), and no task that passed every trial in the baseline fails every trial now. The task rule applies only where both sides have at least `--min-regression-trials` graded trials (default 3).
