# Design decisions

Each section describes a decision sift has shipped, why it was made, and what it costs. The direction these choices are meant to support is in [north-star.md](north-star.md).

## Running a trial and grading it are separate steps

`sift run` launches the agent once and writes the trial to disk: `run.json`, `output.txt`, `diff.patch` and, when steps were recorded, `trace.jsonl`. `sift grade` reads those files and never starts the agent.

Steps come from the agent program's own output. `trace_parser` in a config names the parser (`claude`, `codex`, `pi` or `opencode`) and defaults to `auto`, which uses the `program` the runner reports in `agent.json` when that is one of these. The bundled runners report it, so their trials have steps without any setting. `trace_parser = "none"` turns parsing off, and only with that line in the config can a runner write `trace.jsonl` and `usage.json` itself. When sift parses the output, `output.txt` holds the agent's final message and `stdout.txt` holds everything the program printed, so a later parser can read the trial again. With parsing off, `output.txt` holds everything the runner printed.

The trial folder is in reach of the agent, so a file found there when the agent program ends may be the agent's. What sift does about it:

- `grades`, `run.json`, `output.txt`, `diff.patch`, `stdout.txt` and `stderr.txt` are sift's alone to write. One that is there already is renamed to `NAME.found` (a link too, so sift never writes through it) and the trial gets a warning.
- Unless the config says `trace_parser = "none"`, `trace.jsonl`, `usage.json` and `trajectory.atif.jsonl` are set aside the same way, and sift writes them from what the program printed, which reaches it through a pipe.
- Only with `trace_parser = "none"` in the config are the runner's own `trace.jsonl` and `usage.json` used. `trace_written_by` in `run.json` is then `runner` and not `sift`: the agent could have written them.
- `trace_parser = "auto"` reads the program from `agent.json`, which lies in the same folder. An agent that rewrites that file to a program sift cannot parse gets a trial with no trace: the files in the folder are set aside all the same, and a `trajectory` check with tool rules answers `error`. A runner that writes its own trace under `auto` gets the same, with a warning that names the config line to add.
- The bundled runners start the agent without any `SIFT_*` variable, `SIFT_RUN_DIR` included, though an agent on Linux can still read it from the runner through `/proc`. A task with no workspace still runs in the trial folder itself.
- A check that runs a command (`exec`, `command`, `test_truth`, `own_tests`, `ael`) runs the agent's code with `SIFT_RUN_DIR` set. After each such check sift puts back any of `run.json`, `output.txt`, `diff.patch`, `trace.jsonl`, `stdout.txt` and `stderr.txt` that changed, and the check's notes say so.
- The `grades` folder is put back too, since a command could write another grader's grade or a review there. Sift reads the folder before the first check. After each check it compares, and where anything differs it renames the whole folder to `grades.found` (or `grades.found.2`, and so on), which nothing reads, and writes `grades` again from what it read. It does not repair the folder in place: a command can leave entries that cannot be listed, emptied or removed. The check's notes name what differed and the kept folder. What the grading's own checks wrote in `SIFT_GRADE_DIR` is carried over.
- A check's log (`artifacts/<check>.log`, or `.json` for `ael` and `decision_model`) is saved as a new plain file that replaces whatever has its name. Sift opens each folder below the trial folder without following a link, so a FIFO or a link that the check's command left at the log's name is replaced and never written through, and a folder there is renamed out of the way. A log that cannot be saved this way is left unsaved: a folder on the way that is no longer a real folder, or one sift may not write in. The check's notes then say so, its result names no log, and its answer stands; the grading goes on. After each check sift makes the grading's own folder and its `artifacts` again where the command left something else, so a later check keeps its log; where it cannot, for example while a process the command left running keeps a link there, the later logs are lost and the checks' answers still stand. On Windows the log is written by its path as before.
- A grading writes its `grade.json` into a folder that no command was told of, and moves in the files and folders its checks wrote. A link directly in `SIFT_GRADE_DIR` is left behind; one deeper in, such as `artifacts/latest`, is kept. The folder named by `SIFT_GRADE_DIR` could be swapped for a link, and the grade then landed where the link pointed.
- So that putting the folder back never undoes someone else's write, a grading holds a lock on the trial (`.grades.lock` in the trial folder) from its first check to its saved grade. A second `sift grade` on the same trial waits for it, and `sift serve` rejects a review with `trial_being_graded` until it is released. `sift grade` takes the lock also to read a saved grade, since a grade it found while another grader's command ran could be one that command had planted. `sift serve` waits one second for the lock before it rejects the review, which covers two reviews saved at once.
- Sift holds the bytes of a file under `grades` only up to 1 MiB, and of all files up to 64 MiB, reviews and grades first. A larger file, such as an artifact an earlier command left, is compared by inode, size and times. If it is unchanged it is moved into the rebuilt folder; if it changed it stays in `grades.found`.

What this does not cover:

- A process that a command leaves running can change a file after sift put it back.
- A writer that does not take the lock, such as a review file edited by hand while the trial is graded, can still write during grading.
- A command that deletes the lock file lets `sift serve` accept a review during the next check.

In the last two cases the review is not lost: it is in the `grades.found` folder that the check's notes name. `sift report` and the pages of `sift serve` take no lock, so one read while a check runs can show what its command planted until the check ends.

Two more things a command can do end the protection outright: kill the `sift grade` process, so that nothing is put back, and hand the trial folder to another user id through a user namespace, so that sift may no longer rename anything in it. The second leaves an error on the check; the first is seen only as a grading that stopped.

A link that you made under `grades`, such as `_human` pointing to a shared folder, is compared by its target alone, so a change behind it goes unseen. Without a sandbox, code that sift runs can write wherever you can.

A trial with no `trace.jsonl` says so in `sift inspect`, and `sift report` counts such trials. An empty `trace.jsonl` means steps were recorded and the agent made no tool call. A Python target always gets the file, so one that never calls `ctx.trace` looks the same as an agent that used no tools.

`turn` in a step counts model replies, starting at 1, so two calls a model made in one reply have the same number. Claude Code prints one row per part of a reply, all with the reply's message id; pi prints one message per reply and opencode one step. `codex exec --json` marks no boundary, so sift counts a new reply at the first reasoning, message or call that starts after a call's result has arrived.

In a Codex trace, one command or file change is one call. Codex prints an `exec` call around the commands and file changes one piece of code makes; sift leaves that wrapper out, gives the calls inside it one turn, and keeps an `exec` that wraps nothing. A finished call always has a `tool_result`, with empty output where Codex printed none, as for a file change. A call with no `tool_result` was cut off before it finished. A call whose arguments Codex did not print has `"args_recorded": false`, and a `tool_args` rule on it answers `uncertain`. An item of a type sift does not know is saved as an `unknown_item` event, which no check counts.

An event also says when it happened and how a call ended, where the agent program says so. A field the program gave nothing for is left out, so a missing `exit_code` never means 0 and a missing `ms` never means no time.

- `at` is the time of the event, ISO 8601 in UTC with milliseconds: a `tool_call` when the agent made it, a `tool_result` when the result came back, a `message` when its text was complete.
- `ms`, on a `tool_result`, is how long the call ran.
- `exit_code`, on a `tool_result`, is what a shell command returned.
- `is_error`, on a `tool_result`, is the agent program's own verdict on the call, and the programs differ: opencode does not count a command that exits non-zero as an error. Look at `exit_code` for a command's status.

| Program | `at` on `tool_call` | `at` on `tool_result` | `ms` | `exit_code` |
|---|---|---|---|---|
| Claude Code | when the call was printed | when the result was printed | none | only a `Bash` command that failed |
| Codex | none | none | none | every finished command |
| pi | when the reply that asked for it ended | when the result message was made | pi's own measure | `bash` |
| opencode | when the call started running | when it ended | end minus start | `bash` |

Claude Code prints no duration for a call. The time from a `tool_call` to its `tool_result` includes hooks, permission checks and, for calls made in one reply, the wait for the calls before it.

A trace saved by an earlier sift keeps its turn numbers and its doubled Codex calls, and `sift grade --regrade` reads `trace.jsonl` as it is. `sift reparse` rebuilds it from `stdout.txt`:

- Each trial whose output sift parsed saves `trace_from` in `run.json`: the parser, the parser's revision and the sift version. The revision is a number in sift's source that goes up with every change to what a parser makes of the same output, and a test fails when the output for the fixtures changes and the number does not. The sift version alone would not do: trials are run from a checkout between releases.
- `sift report` notes for each config how many trials have a trace from another revision than the current one, a trial from before the revision was saved included.
- `sift reparse` parses each such trial's `stdout.txt` again. Where the trace or the token counts come out different, the old trace is kept as `trace.jsonl.before-reparse`, the new one is written, the usage in `run.json` is replaced (with the cost worked out again from the prices saved with the trial, where those apply), and each of the trial's grades is marked stale, so that the report says so and `sift grade --regrade` replaces it. A review you saved is left as it is.
- It does not redo what else a trial derived from its output when it ran: `output.txt`, the warnings about work outside the workspace, the trajectory file, and the decision that a trial failed before any model call.
- A trial without `stdout.txt` is skipped: a trial whose runner wrote the trace, a Python target, or a trial whose output the parser kept whole.

`run.json` also says what produced the trial, so later analysis can leave out trials from an older agent or model:

- `batch_id` names the `sift run` call that started the trial. Every trial of one call has the same value.
- `experiment` is the name given with `sift run --experiment <name>`, or `null`. One name can span any number of calls. With it, `-n` counts only that experiment's trials, so a new experiment starts from zero.
- `sift_version` is the sift that ran the trial.
- `agent` holds what the runner reported: `program`, `version`, `model` and `settings`, each optional. A runner reports them by writing `agent.json` into `$SIFT_RUN_DIR`, for example `{"program": "claude", "version": "2.1.355 (Claude Code)"}`. The bundled runners do this. A runner that starts the agent without some of its variables can list their names under `env_kept_out` in the same file; sift adds them to the trial's `env_kept_out` and does not keep the key under `agent`.
- An agent id is a 12-character hash of `agent.program`, `agent.version`, the model and the saved config. Sift does not store it in `run.json`; it computes the id when it reads a trial, so trials saved before the id existed have one too. Two trials share an id only when all four match, so editing any config value starts a new id, except `[prices]`. `sift inspect`, `sift report --json` and the review server show it.
- `agent.model` is the model the provider says answered, which can differ from the `model` you asked for when that name is an alias. If `agent.json` does not give one, sift reads it from the agent's output when the trace parser is `claude` or `pi`. `codex exec --json` does not print a model, so the field stays empty for Codex.

Both fields are `null` on runs saved before sift recorded them.

### Batch names

A batch can have a name, given with `sift run --name` or in the web UI. It is kept in the batch's record, `runs/<suite>/<batch_id>.batch.json`, a JSON object with `batch_id`, `name` and [`run`](#batch-progress), and not in `run.json`, so a rename never rewrites a trial. Keys this version of sift does not know are kept when the record is written. A batch without a record has no name. A call that has no trial left to run writes none.

A name is at most 80 characters on one line, trimmed, without control or invisible characters; an emoji that needs a variation selector or a joiner is refused for that reason. Names need not be unique, and no command takes a name where it takes a batch id. A rename is made under `runs/<suite>/.batches.lock`, and of two writes the later one stands. A record that holds a name sift would refuse, or cannot be read, is shown as no name.

### Batch progress

`sift run` writes what it is doing under `run` in the batch's record, so that another process can follow it:

| Key | Holds |
|---|---|
| `started_at`, `ended_at` | When the call began and left. `ended_at` is `null` until it has |
| `end` | `finished`, or `interrupted` when the call left by an exception or was [stopped](cli.md#stopping-a-command) by Ctrl-C, SIGTERM or SIGHUP. `null` while it runs, and for a process that SIGKILL ended |
| `heartbeat_at` | Rewritten every 15 seconds while the call runs, so that a killed process can be told from a slow trial |
| `jobs`, `grader` | `-j`, and the grader that `--grade` named or `null` |
| `planned` | Per task and config slug, how many `trials` the call runs. Written before the first |
| `started` | By trial id, the `task`, `config` slug and `started_at` of each trial that has started |
| `eval` | What the eval was before the first trial, as hashes for the tasks the call runs: under `graders`, per grader and task, one of its `checks` with all they read and one of the `decisions` for that task; under `known_runs`, one per known run; and the `sift_version`, which is in none of the hashes. A hash is `null` when a file could not be read. Records written by an older sift lack the key |

`eval` is there so that a batch can be told from one that ran before the eval was last changed. A grade cannot tell that, because its hash is of the grader it was last graded with. [`sift report --ready`](cli.md#telling-when-an-eval-is-ready) reads it.

The record does not count finished trials: a started trial is finished when its `run.json` exists. A record that cannot be written does not stop the run, which says so in its warnings.

An agent run is slow and costs money; a grader is a few checks and maybe one judge call. When the two are coupled, every edit to a check pays for the agent again. When they are separate, you can rewrite a rubric, add a hidden test or swap the judge model and run `sift grade --regrade` over trials you already paid for.

The cost is that the trial directory must hold everything a grader could ever need. That is why sift records the diff against a verified baseline rather than keeping the workspace around.

### Agent settings

Claude Code, Codex and opencode read plugins, skills, hooks, MCP servers and instruction files from the home folder of whoever starts them. A trial therefore runs with the setup of the machine it ran on, and the same eval gives different trials elsewhere. `inherit_env = false` does not change this: the programs find those files through `HOME`, which they need.

- `agent.settings` in `run.json` is `"user"` or `"isolated"`, as the runner reported it in `agent.json`. The bundled runners report it. `"user"` means not isolated: the agent started with whatever settings the home folder it ran in holds, which inside a container is not your own. It is absent when a runner does not say or says something else, and `sift report --json` counts those trials under `untracked` in each config's `agent_settings`.
- `agent.loaded` holds what Claude Code printed when it started: the names under `plugins`, `skills` and `mcp_servers`, and `hooks_run`, the number of hooks that ran. The lists include what the program ships with, so compare two trials by their lists. The other programs print no such list, and a `loaded` that a runner writes into `agent.json` is not kept.
- `agent_settings = "isolated"` in a config asks the runner to start without your setup. Sift passes it as `SIFT_AGENT_SETTINGS`; only the runner can carry it out. The key is part of the saved config, so isolated trials have their own agent id. When the runner does not report `"isolated"` back, the trial gets a warning. That includes every trial of a Python target, which the caller's own code starts.

What the bundled runners do with it, checked against Claude Code 2.1.355, Codex 0.179.0 and opencode 1.18.33 on Linux:

| Runner | Isolated start | Still loaded | Login |
|---|---|---|---|
| `run-claude.py` | A new, empty `CLAUDE_CONFIG_DIR`, removed after the trial. No plugins, skills, hooks, MCP servers, user `CLAUDE.md` or claude.ai connectors of whoever runs sift, and no `CLAUDE` variable that neither a login nor the config needs | The workspace's own `CLAUDE.md`, `.claude/` and `.mcp.json`, and what Claude Code ships with | `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN` or `CLAUDE_CODE_OAUTH_TOKEN` if set, or Bedrock or Vertex through `CLAUDE_CODE_USE_BEDROCK` or `CLAUDE_CODE_USE_VERTEX` (not tried). Otherwise the access token of the saved login is passed in the environment, when it outlasts the trial's `timeout_secs`. A login in the macOS Keychain is not read |
| `run-codex.py` | A new `CODEX_HOME` under `~/.cache/sift`, removed after the trial. No `config.toml`, MCP servers, plugins, hooks or user `AGENTS.md`, so Codex runs with its own defaults for model, effort and approvals | The workspace's own `AGENTS.md`, and skills under `~/.agents/skills`, which Codex finds through the home folder. Not the workspace's `.codex/` folder: Codex reads that only in a project the left-out `config.toml` marks as trusted | `CODEX_API_KEY` if set, otherwise a copy of `auth.json`, see below |
| `run-opencode.py` | New home, config, data and state folders for opencode, removed after the trial. No `opencode.json`, plugins, MCP servers, agents, user `AGENTS.md` or skills of whoever runs sift, those in `~/.agents/skills` and `~/.claude/skills` included, and no `OPENCODE_` variable that neither a login nor the config needs | The workspace's own `AGENTS.md`, `opencode.json`, `.opencode/` and skills, what opencode ships with, and the machine's managed settings (`/etc/opencode` on Linux) | A provider's key in the environment, or the saved `auth.json`, which is linked and not copied: a login opencode renews during a trial is renewed in your own file |
| `run-pi.py` | Refused: the trial ends as `infra_error` | | |

opencode finds skills through the home folder, so empty `XDG_CONFIG_HOME` and `XDG_DATA_HOME` folders alone do not keep yours out. In one eval, 17 trials of a model loaded the skill of whoever ran sift that asks for a design approval before any change: 2 passed and 15 changed nothing. The five that did not load it all passed. How `run-opencode.py` keeps them out:

- It moves opencode's home folder with `OPENCODE_TEST_HOME`, which only opencode reads, and leaves `HOME` alone. A new `HOME` would also take the settings and caches of git, uv and every other program from the commands the agent runs.
- opencode's documentation does not mention that variable. Before each trial the runner therefore asks `opencode debug paths` which folders opencode uses, which takes about two seconds, and ends the trial as `infra_error` when one of them is yours.
- The commands an agent runs read the XDG folders too, so the new ones hold links to everything in yours except opencode's own. Where Windows does not allow links, they are left out.
- A provider that only your `opencode.json` defines is missing from an isolated trial. Define it in the workspace's `opencode.json`, or in `OPENCODE_CONFIG_CONTENT` under `[env]` in the config.

A task with no `workspace` starts the agent in its run directory, which lies inside your project. Claude Code reads `CLAUDE.md` from the start directory and every folder above it, so an isolated trial of such a task can still read your project's instruction files. `sift init` writes `AGENTS.md` into the eval folder, and a trial of a task with no `workspace` runs inside that folder, so an agent program that loads `AGENTS.md` from parent folders reads it.

`sift run` is often started by an agent, from a shell its own session owns. A Claude Code session exports variables to that shell that tie a `claude` process to the session: its ids, its task list, and the socket and token of its message channel. A trial that inherited them wrote its tasks into the calling session's task list. Sift keeps them out of every trial, whatever `agent_settings` says, the way it keeps out git's repository variables:

- `CLAUDECODE`, `CLAUDE_CODE_SESSION_ID`, `CLAUDE_CODE_BRIDGE_SESSION_ID`, `CLAUDE_CODE_TASK_LIST_ID`, `CLAUDE_CODE_SESSION_ATTENDED`, `CLAUDE_CODE_ENTRYPOINT`, `CLAUDE_CODE_EXECPATH`, `CLAUDE_PID`, `CLAUDE_JOB_DIR`, `CLAUDE_EFFORT`, and every name that starts with `CLAUDE_CODE_MESSAGING_` or `CLAUDE_CODE_CHILD_`.
- What you set for a login or for configuration reaches the runner: `ANTHROPIC_API_KEY`, `CLAUDE_CODE_OAUTH_TOKEN`, `CLAUDE_CODE_USE_BEDROCK`, `CLAUDE_CONFIG_DIR` and every other name not listed above. Under isolated agent settings `run-claude.py` then drops some of them before it starts the agent, as described below.
- A name the config sets under `[env]` reaches the runner with the config's value.
- `env_kept_out` in `run.json` lists the names that were present and kept out, never their values, and `sift inspect` prints them. One of the `CLAUDE` names above says the trial was started from inside a Claude Code session; another `CLAUDE` name there was dropped by the runner for an isolated start.

The list holds what Claude Code's documentation says it sets for the commands it runs, plus three names seen in a session of 2.1.355; a later version can add a name sift does not know. A variable the calling session got from its own settings, such as `CLAUDE_CODE_ENABLE_TODO_TOOLS`, looks the same as one from your shell profile, so sift cannot keep it out by name. Two things are done about it:

- `agent_env` in `run.json` lists the names, never the values, of the variables an agent program reads that sift gave the runner and the runner did not report as dropped: those starting with `CLAUDE`, `ANTHROPIC_`, `CODEX_` or `OPENAI_`. What a runner sets itself for an isolated start, such as `CLAUDE_CONFIG_DIR`, is not in the list. `sift inspect` prints the names, `sift report --json` counts the trials of each config per set of names under `agent_env`, and `sift report` adds a note when the trials it read did not all have the same set. `agent_env` is `null`, and the trial left out of the count, where sift does not know what the agent got: a trial in a sandbox, whose wrapper decides what crosses into it, a Python target, a trial that ended before the runner ran, and one saved before this was recorded. A trial that ended as `infra_error` is left out of the count too.
- With `agent_settings = "isolated"`, `run-claude.py` starts Claude Code without any `CLAUDE` variable except those a login, the model provider or a gateway needs and two paths of the machine (the list is in the runner, from Claude Code's documentation of 2026-12-24; `CLAUDE_CODE_DISABLE_THINKING`, which some gateways need, is not on it because it changes what the agent does) and those the config names in `passthrough_env` or sets under `[env]`. The runner reports the names it dropped, and they are added to the trial's `env_kept_out`. A login variable the list lacks stops the agent from signing in until it is named in `passthrough_env`.

`ANTHROPIC_` variables are recorded and not dropped, since they hold the login and the provider's address; `ANTHROPIC_MODEL` and the like therefore still reach an isolated trial. `run-codex.py` drops nothing. Under isolated agent settings `run-opencode.py` drops the `OPENCODE_` variables that are not for a login, the list of models or a fact about the machine, unless the config names them in `passthrough_env` or sets them under `[env]`, and reports their names for `env_kept_out`. `agent_env` does not list the variables of pi and opencode. `inherit_env = false` gives the runner `PATH` and the names in `passthrough_env` and nothing else.

Codex replaces the refresh token when it renews a ChatGPT login, and the old token stops working. It renews 5 minutes before the access token ends (a token runs 10 days), or after 8 days for a token that carries no end date. A renewal made on the copy leaves your own `auth.json` with a dead token until the trial ends, and other trials would copy that. So `run-codex.py`:

- refuses an isolated start when Codex would renew the login before the trial's `timeout_secs` have passed. Once the renewal is due, starting `codex` once does it; in the minutes before that, wait, lower `timeout_secs` or set `CODEX_API_KEY`;
- moves a login that Codex renewed during a trial anyway (it also renews after a rejected request) back to your `CODEX_HOME`, when the copy holds a new refresh token for the same account and your file has not changed meanwhile;
- keeps its directory when that move fails, since the directory then holds the only login that works. It says where in the trial's `stderr.txt`; `sift run` does not print it, so look there if Codex reports that you must log in after isolated trials.

Between a renewal inside a trial and that trial's end, another trial or your own Codex that needs to renew will fail.

At the time limit sift stops the runner and the runner still removes its directory. A runner that has to be killed leaves it behind in the temporary folder or in `~/.cache/sift`; for Codex that directory holds the copy of `auth.json`.

### Token counts and cost

`usage` in `run.json` holds what the agent program reported about the trial.

- `input_tokens` is all input the model read, the part served from a cache included, and it means that for every program. Claude Code, pi and opencode print cached input apart from the rest, so sift adds it in; Codex already counts it in. A Claude Code session reads nearly all its input from the cache: for a one-line question it printed 6 input tokens beside 67,677 read from the cache and 20,377 written to it.
- `cache_read_tokens` and `cache_write_tokens` are the cached part, present when the program printed cache figures. Input that was not read from a cache is `input_tokens` minus `cache_read_tokens`.
- `cost_usd` is present when the program printed a cost. Codex prints none, so a Codex config has no cost per successful task unless the config sets `[prices]`. `sift report` says for how many trials a config has a cost, and `cost_runs` in `--json` holds the two numbers.
- With `[prices]` in the config, a trial whose program printed token counts and no cost gets `cost_usd` from them, and `cost_from` is `"prices"` beside it. The prices are US dollars per million tokens: `input`, `output`, and optionally `cached_input` and `cache_write`, each of which is charged at `input` when it is not set. `input_tokens` holds the tokens read from a cache and written to one, so those are taken out before the input price is applied. A cost the program printed is kept and the prices are not applied to it. A printed cost of 0 counts as none, because opencode, and pi for a model it has no price for, print 0 beside real token counts. Sift ships no prices; they are yours to look up and to keep current, and a trial keeps the cost it got when it ran. The prices are saved with the trial's config and are left out of its agent id.
- Three cases leave a trial without a cost though its config has prices. A trial that ran with another model than the config's own (`sift run --model`) gets a warning in place of a cost, since one table cannot be right for two models. Usage with no token count sift can read gets none. A Codex trial that was stopped or whose turn failed printed no token counts, so it has none either, and `max_cost_usd` cannot apply to it.
- A cost worked out from prices counts for `max_cost_usd` and for the cost per successful task. A fail on `max_cost_usd` from such a cost is not `checked` in the graded verdict: a table without `cached_input` charges cached tokens in full, so the figure can be too high. The cost per successful task divides by the passes among the trials that have a cost.
- A trial saved before sift added cached input has no `cache_read_tokens`, and its `input_tokens` is the program's own figure. For Claude Code, pi and opencode that figure leaves cached input out, so compare token counts only between trials that have the cache fields.
- With `trace_parser = "none"`, a runner that writes `usage.json` itself decides what the fields hold. With a parser the file is not read.

### Cost limits

A model that repeats one command until the time limit costs more the longer the limit is. One trial made the same call 328 times in 10 minutes. Two limits stop that:

- `max_cost_usd` in a config is for one trial. The runner stops the agent, and the trial is an `agent_error` whose diff is kept and graded like any other. The step that reaches the limit is paid for in full, so a trial can end a little above it.
- `sift run --max-cost-usd USD` is for one call. A trial starts only when the call stays within `USD` even if every running trial reaches its own limit, so every config in the call needs one. A trial that has to wait for a running one to end does so. When none is running and the next does not fit, it is not started, and `sift run` says how many were not.

What the limits do not see:

- Calls to a judge model by a `decision_model` check.
- The steps of an opencode subagent, for which opencode prints no cost. Deny the `task` tool in `OPENCODE_CONFIG_CONTENT` under `[env]` when the limit has to hold: `{"permission": {"task": "deny"}}`.
- What a trial really cost when it reported no cost, such as one that ended in an infra error. It counts as its whole `max_cost_usd`.

opencode prints a cost of 0 for a model it has no price for. A trial with a limit then ends as `infra_error` after its first step, since it could spend without end.

## A workspace is rebuilt from the baseline, never kept

A task that declares `workspace` gets a fresh copy of the fixture (copy-on-write where the filesystem supports it), committed as a single-commit git repo. Sift records the baseline tree hash, lets the agent work, captures `diff.patch`, then deletes the copy.

The runner is started in that copy, with `PWD` set to it. Starting a program in a folder does not change the `PWD` it inherits, and opencode takes its working folder from `PWD`: an opencode trial once worked in the folder `sift run` was started from, read the hidden tests and edited the repository under test.

Nothing stops an unsandboxed agent from working elsewhere, and what it does there is in no diff, so no check sees it. Sift reads the trial's trace for two signs and puts a warning on the trial, which `sift inspect` prints and `sift run` repeats once for the whole call:

- a file-writing tool was given a path outside the workspace (`Edit`, `Write` and `NotebookEdit` of Claude Code, `edit`, `write` and `apply_patch` of opencode and pi, a `file_change` of Codex);
- a shell command changed to an absolute folder outside it with `cd`.

Of 250 real trials of the four programs on one eval, three were flagged, all for a helper script Claude Code wrote under `/tmp` or the home folder; the opencode trial above is flagged for both signs. The limits:

- A command that writes elsewhere without such a `cd`, through a redirect, `cp` or `git -C`, leaves no sign.
- Reading outside the workspace is not flagged. For hidden tests see the overlay warning below.
- The verdict does not change. A flagged trial that passed may have passed with help from outside, and one that failed may have done its work in the wrong place.
- A trial in a sandbox is not read this way, because its trace holds the sandbox's own paths.

When a check needs files on disk, sift rebuilds them: copy the fixture again, check that its tree hash matches the one in `run.json`, apply the patch, then copy in the task's `overlay` files. `sift run -g` and `sift grade --regrade` a month later go through this same routine, so a live grade and a regrade see the same workspace.

The rebuild happens once for each grading, and every check of that grader that needs a workspace runs in the same folder, in the order the grader lists them. A later check sees the files an earlier one wrote, so one check can build and the next can test what it built. The folder is removed when the grading ends.

If the fixture has changed since the trial ran, the hashes differ and the check returns `error` with both hashes. Grading against a different starting state would give a confident answer about the wrong code.

The `overlay` directory is how hidden tests work: its files enter the workspace only after the agent has exited, so the agent cannot edit them and does not come across them.

It can still go looking. Without a `sandbox` in the config the agent runs as the user who started sift and can read the overlay folder where it lies on disk. Sift does six things about that, none of which closes it:

- `sift run` warns when a task with an overlay runs under a config with no sandbox.
- Such a trial stays marked. `sift inspect` and the trial's page say that the agent could open the hidden tests, `sift report` counts those trials, and `sift gate --require-sandbox` fails on them. The mark says nothing about whether the agent did. It is worked out from the task and config saved with the trial, and from `in_sandbox` in `run.json`, which is `false` for a Python target even when its config names a sandbox. Trials from before `in_sandbox` was recorded go by the config alone.
- The overlay's path and the task's `expected` are left out of `SIFT_TASK_JSON`, so sift does not tell the runner, or the agent it starts, where the folder is or what the answer is. The bundled runners also pass no `SIFT_*` variable to the agent. On Linux an agent can read the runner's own environment through `/proc`, also in a sandbox, since the bundled wrappers run the runner in there with the agent. That environment still holds the task's other keys, the config and the trial folder's path; `expected` and the overlay's path are not there. macOS and Windows were not checked.
- A trial whose agent printed the overlay's path anyway gets a warning in `run.json`, shown by `sift inspect`. No warning proves little: an agent can list a folder without ever printing its full path.
- A grader with an `overlay_guard` check fails a trial whose trace holds a tool call that names the overlay folder or a path inside it. A path argument, such as the file of a read tool, is normalised and judged by where it leads; a relative one is read from the folder the trial ran in, which `run.json` records as `workspace.path`. Every other string, such as a shell command, is searched for the folder's path as written, also with the home folder spelt `~` or `$HOME`.
  - It misses a read that never names the folder:
    - a call that names a folder above the overlay and reads down from it, such as `grep -r` over the eval folder, a glob through `overlays/*`, or a copy of the whole eval;
    - a command that first changes into a folder above the overlay;
    - a path a command builds itself;
    - a path in a command's text that is relative, not in normal form or spelt through a link, unless it still spells the whole folder;
    - a path through a link the agent made in its workspace, since the workspace is gone by the time the trial is graded;
    - `~` or `$HOME` in a trial whose config set its own `HOME`: the spellings are built from the home folder of whoever grades.
  - It fails two kinds of trial that opened nothing: one whose call only mentions the path, such as a file the agent wrote that quotes it, and one that names a path that only ends like the overlay's, such as a copy of the eval under another root.
  - A trace that records no tool call with its arguments gives `uncertain`, because it shows nothing. A missing `trace.jsonl` gives `error`, and so does an unreadable line in a trace that shows no such call.
  - Under a config with a `sandbox`, the trace holds the sandbox's own paths. Only the overlay's path on this machine is searched for, and a trial with no such call passes whatever else its trace holds or lacks. That is right for a wrapper that hides the disk. A wrapper that leaves it in view, such as `snippets/sandboxes/nix-develop.py`, is covered only as far as the agent names the folder by its full path, or by `~` or `$HOME`. A Python target is never run in the config's sandbox.
- An `eval_guard` check searches the same way for the whole eval folder, recorded as `suite_dir` in `run.json`, and fails a call that names it or anything in it, another trial's folder included, apart from the trial's workspace and trial folder.
  - It misses the same reads as `overlay_guard`, except a call that names the eval folder or a folder in it above the overlay.
  - A path that only ends like the eval folder's is left alone where it lies inside one of the trial's own paths, or ends a relative path without `..` or a URL other than `file:`. In the middle of an absolute path without `..`, as `/app` is in `/usr/share/app`, it is judged by where the whole path leads.
  - On Windows it misses a second path joined to one of the trial's own as `=C:\...`.
  - It fails two kinds of trial that stayed out: one whose trial folder was moved out of the eval folder before grading, since its own folder is then no longer where the trace says, and one that wrote a space in its own folder's path with a shell escape (`my\ runs`).

Only a sandbox that does not mount the eval folder keeps the hidden tests unread.

Where workspaces are made matters too. Sift creates them in the system's temp folder, and an agent can list the folders above its own. For a config with no sandbox, `sift run` warns when that temp folder lies inside the eval's folder or one or two folders above it (the home folder and the filesystem root do not count). The eval's files are then one listing away, hidden tests and earlier trials included. In the one real case of an agent reading hidden tests, `TMPDIR` pointed at a folder next to the eval.

The `.git` in the workspace belongs to the agent for the length of the trial: it can commit, rewrite history or delete the folder. Sift does not read the diff from it. When the workspace is made, sift keeps its own copy of the one-commit repository in a second temporary folder, outside the workspace and so outside what a sandbox gives the agent, and after the agent exits it runs `git` on that copy with the workspace as the work tree. Sift therefore neither runs nor trusts anything the agent left in `.git`, and it compares each file by its content. The cost is a second copy of the fixture's git objects for each trial.

These limits remain:

- An agent can keep a change out of the diff. A file matched by a `.gitignore` it wrote is not in `diff.patch`. It is also absent when a grader rebuilds the workspace, so it cannot make a test pass.
- The same holds for a file the fixture's own `.gitignore` matches, even when the agent ran `git add -f` on it and committed it: sift does not read the agent's index, so nothing says the file was meant. A task whose answer is an ignored file needs that pattern taken out of the fixture's `.gitignore`.
- Both kinds are on record when the agent made or changed the file. `run.json` lists the first 20 such files under `workspace.ignored_paths`, with the full number in `ignored_paths_count`, and the trial shows the record gap `files left out of the diff by a .gitignore`. An ignored file the fixture came with, such as a `dist/` folder or a `.env`, is not listed while its size and time are what they were when the workspace was made. Files under the config's own `ignore_globs` are never listed: the eval's author chose to leave those out.
- What git cannot record is left out the same way and listed under `workspace.uncaptured_paths`, with the gap `files git could not record`: a path through a folder named `.GIT`, a folder nobody may open, and a repository whose `.git` sift could not move (see the next point). The rest of the diff is still captured.
- A repository the agent made inside the workspace, with `git init` or `cargo new`, is captured as ordinary files, also when it stands where a file of the fixture was: for the length of the capture sift moves its `.git` into sift's own git folder, outside the workspace, and reads nothing in it. The `.git` itself is not in the diff, so the rebuilt workspace has the files and not the repository.
- A file the agent stops ignoring is in the diff as a new file. The fixture's own copy of it is removed from the rebuilt workspace before the patch is applied, so the agent's version is the one graded.
- Three things leave no record: files inside a folder named `.git` that is not a repository, files that exist only in the history of a repository the agent made, and what the agent did inside a repository that came with the fixture without committing it there.
- For a repository that came with the fixture, the patch records the commit it is at. An agent can link that repository's `.git` to one outside the workspace and so get the outside repository's commit id into `diff.patch`. Nothing else of it is read.
- A file git takes for binary, which one NUL byte or a `-diff` line in `.gitattributes` is enough for, is in the patch and in the rebuilt workspace, but `diff_guard` cannot scan its lines. With `anti_cheat` the check therefore fails on such a file when its name says it is source the built-in patterns are written for (`*.py`, `*.pyi`, `*.js`, `*.jsx`, `*.mjs`, `*.cjs`, `*.ts`, `*.tsx`, `*.mts`, `*.cts`, `*.rs`, `*.go`) or matches a glob in the check's `text_paths`. A binary file under any other name, such as a shell script with a NUL byte, still passes unscanned.
- A process the agent left running can change files while the diff is read. A sandbox has to end the agent's processes before it returns.

Each `git` call after the agent has 10 minutes, so a FIFO left where git reads a file fails the capture and does not hold the run open.

## An eval's intent is prose beside its checks

`intent.md` in the eval folder says what a good result is, apart from the prompt, which is what the agent is told, and apart from the grader, which is how sift checks it. You and an agent rewrite it as runs show what was left unsaid, so it is one Markdown file and not a key in each task file. The cost is that a task's prompt and its intent sit in two files and can drift apart. [reference.md](reference.md#intentmd) has the format.

A grade depends on it only where a judge is shown it, with `intent` in the check's `state_fields`. The grader hash then holds the task's part of the text, so editing one task's section leaves the grades of the other tasks current. A judge that asks for the intent of a task without one ends as an error, which `sift validate` reports too. Its other findings in the file are warnings.

Sift gives the file to no runner. As with the hidden tests, that does not close it to an agent without a sandbox:

- A task with no `workspace` runs in its trial folder, which by default lies inside the eval folder, a fixed number of folders below `intent.md`.
- An `eval_guard` check fails a trial whose tool call names the eval folder, but not one whose shell command reaches the file by a relative path, such as `cat ../../../../intent.md`.
- A workspace that contains the eval folder copies the file into every trial. `sift validate` warns about such a workspace.

Only a sandbox that does not mount the eval folder keeps it unread.

## A grade goes stale when its inputs change

Every `grade.json` stores a `grader_hash`: a SHA-256 over the resolved grader spec, the sift version, the contents of every `exec` checker script it calls, a manifest of the task's overlay files, and the parts of the task file that a check reads: `immutable_paths` for `diff_guard` and `own_tests`, `prompt` and `expected` for `decision_model`, with the task's part of `intent.md` if the judge is shown it, and the whole task for an `exec` checker, which gets it in `SIFT_TASK_JSON`. If any of those change, the stored grade no longer matches and `sift grade` reports it as stale instead of reusing it. `sift gate` counts stale grades against `--allow-stale` (default 0) and fails when there are more.

Where the eval lies is not part of the hash, so a moved, copied or cloned eval keeps its grades. A script counts by its content, its file name and its arguments, and a workspace by its folder's name and git ref (`shop-api@main`). A grade made before sift worked this way is stale if its grader has an `exec` check: `sift grade --regrade` replaces it.

Without the hash, editing a checker script would leave old grades looking current, and a gate could pass on results the current grader never produced.

## A proposed grader is previewed without running anything

A [proposal](reference.md#proposals) says which saved verdicts it would change before anyone accepts it. An agent wrote the text, so working that out runs no command and calls no model.

For each saved trial, a check that is the same in both graders keeps its saved answer. A new or changed check is run when its type only reads the trial's files: `diff_guard`, `trajectory`, `output`, `overlay_guard` and `eval_guard`. The answers are then combined as in a grading, into the verdict and the graded verdict, which a change to `[outcomes]` can move alone. A check that stops with an exception on a saved trial makes the proposal refused.

There is no preview, and the proposal says why, when only a real grading could tell:

- A new or changed check runs a command, calls a judge, or needs the trial's workspace. A judge that is shown the intent counts as changed when the proposal changes the intent of a task, and a try shows it the proposed text.
- A check that runs a command was removed or moved. These checks share one workspace, so a build step that is gone can change what the tests after it answer.

Some trials are left out and counted: one whose saved grade is not by the grader as it is now, and one where a judge that was skipped would count. A trial graded by the same grader under another version of sift is compared and counted apart, because sift's own checks can differ between versions. On an eval with 433 graded trials a preview takes under a second. It starts no trial after its time limit, but it cannot stop a regular expression that is already running.

Accepting a proposal changes the files it names (the grader's, `intent.md`, a task's hidden tests, or those of a new task) and no grade. The trials are graded again after that.

The changed verdicts do not say whether a check is right. In a test on 399 saved trials, one check gave the right answer on both trials it was written for and failed all 26 passing trials of another task. So the check is also run on examples the agent names with the answer each should get, on one trial per task that sift picks, and on every trial for a count per task. An example that came out wrong stays visible when a later revision leaves it out.

### A check that runs a command is tried first

A new grader's commands and judges run after you accepted it, or earlier when you allow a try. The permission is for the revision you read. `sift serve` only records it, and the agent's `sift mcp` process does the run, on the examples, sift's picks, and the known runs that no preview could tell about.

Each trial is copied to a temporary folder without its grades and graded there, because a command can write to the trial's folder. The whole grader runs, since its commands share one workspace. Only the answers of the checks without a preview are kept: `overlay_guard` and `eval_guard` compare paths, and the copy has another one.

## Cheap checks run first and can stop the pipeline

A grader is an ordered list of checks. When a check marked `required = true` returns `fail` or `error`, the verdict is settled: nothing after it can change the grade. The remaining checks still run, so every trial has an answer from every check, and their results are saved with `"counted": false`. Judge checks (`decision_model`) are the exception, because each costs a model call: after a required failure they are recorded as `skipped`, and `sift grade --regrade --all-checks` runs them. Put `diff_guard` first and a diff that deletes the tests can no longer pass, whatever the test runner says, and never reaches the judge model.

## Checks look at what the agent did, not what it said

Most built-in checkers read hard evidence: which paths the diff touched (`diff_guard`), the test runner's own summary line (`test_truth`), which tools the trace shows were called and in what order (`trajectory`). They exist because an agent asked to make tests pass has cheaper options than fixing the bug: skip the test, delete it, suppress the type error, swallow the exception.

`test_truth` fails a run that reports `0 passed`, more skips than allowed, or fewer passing tests than `min_passed`. It also fails a run whose test command times out or prints no summary line for the declared framework, because the agent's code runs inside the test process and can cause either; an `error` would leave the trial out of the pass rate. A grader with the wrong `framework` therefore fails every trial. Its score is 1 on pass and 0 on fail, and the counts are in the notes. The command of a `test_truth` check should run tests only: a coverage threshold or a linter in the same command fails the check with no failed test to show, so it belongs in its own `command` check. `trajectory` returns `error` when tool rules are configured but the trial has no trace.

`own_tests` runs the agent's tests on the starting code and on its final code. When they fail on the starting code, sift runs the original tests there too: a suite that was already failing would make any test look as if it needed the change. That answer is `error`, not `fail`, because the agent had no part in it.

These checks catch only the shortcuts they are written for. `diff_guard` matches a fixed list of added-line patterns (`@pytest.mark.skip`, `@ts-ignore`, `except: pass` and others), extendable per check with `extra_patterns`. A shortcut that is not on the list gets through.

## A judge can say it is unsure

`decision_model` asks typed questions (boolean, choice, score) and reads back probabilities. A boolean question passes at or above `pass_above` (default 0.8), fails at or below `fail_below` (default 0.2), and lands in `uncertain` between them.

The grade has four outcomes:

| Verdict | Meaning |
|---|---|
| `pass` | Every check passed |
| `fail` | At least one check failed |
| `uncertain` | No failure, but a judge answer fell inside the band |
| `error` | A checker crashed, timed out, could not parse its input or could not rebuild the workspace |

`uncertain` keeps an unsure judge from being counted as a pass or a fail. Those trials go to the review queue in `sift serve`, and `sift gate` fails if there are more of them than `--allow-uncertain` permits (default 0). `error` is kept apart from `fail` so a broken grader is not reported as a bad agent.

## A second verdict follows the formal model

`grade.json` also holds `graded_verdict`, the verdict of parts 2 and 3 of [formalism.md](formalism.md). Reports, `sift gate` and `sift serve` still read `verdict`; `sift inspect` prints both.

Unless the grader file says otherwise, each check is read as the one observer of a wanted outcome named after it, and how the run stopped is one more wanted outcome, `stopped_normally`, so no check may take that name. A check answers that its outcome holds (`pass`), does not hold (`fail`), or that it cannot tell (`uncertain`, `error`, `skipped`, or the `fail` that a check needing the workspace gets when the diff was truncated).

`stopped_normally` holds for a run with status `ok`, and for an `agent_error` run that exited 0 without timing out: sift records `agent_error` there because it could not capture the diff. It does not hold for a timeout or a non-zero exit. A grade file written before the field existed holds only the status, so every `agent_error` in it counts as not having stopped normally. One answer that an outcome does not hold fails the trial, a pass needs every outcome to hold, and anything else is `unknown`.

| Trial | `verdict` | `graded_verdict.verdict` |
|---|---|---|
| A checker errors and another check fails | `error` | `fail` |
| A checker errors, or a judge is unsure, and nothing fails | `error` or `uncertain` | `unknown` |
| The diff was truncated, a check needs the workspace, and nothing else fails | `fail` | `unknown` |
| The agent timed out | `fail` | `fail` |

A broken checker therefore cannot hide a failure that another check found, and a diff sift could not record in full is not held against the agent.

The graded verdict has a grade: `checked`, `judged` or `unobserved`. A pass is as strong as its weakest answer and a fail as strong as its strongest bad answer. Which answers are `checked` is the subject of [the next section but one](#an-answer-is-checked-when-its-assumptions-hold). The combine rule and the verdict are in `sift_eval/verdict.py`, tested against `formal/table.json`, which the Lean model in [formal/](../formal/README.md) prints for every input.

A grade file written before the field existed gets it from its stored checks when it is read, so nothing needs a regrade. A grader with no checks has `graded_verdict: null`.

### A grader can declare its outcomes

A grader file may name the outcomes its checks observe:

```toml
[outcomes."tests edited"]
kind = "forbidden"

[outcomes."docs updated"]
unobserved = true

[[checks]]
name = "guard"
type = "diff_guard"
outcome = "tests edited"
```

An outcome is `wanted` (the default), `forbidden`, or `watched`, which is reported and never part of the verdict. A check's `pass` is the answer that is good for the trial: a wanted outcome holds, a forbidden one did not happen. `diff_guard` already works that way. For a watched outcome, which has no good answer, `pass` means it holds.

Several checks may observe one outcome. Their answers are combined by the rule of part 2: checks that could not tell are set aside, and the rest must agree. There is no majority vote, so two checks that disagree leave the outcome `unknown`, however many agree with each. While every answer is judged, a second check can therefore only confirm the first or unsettle it; it starts to decide once one of them can be checked.

`unobserved = true` accepts an outcome without looking, at grade `unobserved`, on a trial where none of its checks could tell. Where a check answered, the mark does nothing, so it never turns a failure into a pass. It also does nothing where a check was `skipped`: sift never asked that judge, and `--all-checks` would. A trial that passes only because of the mark has a graded verdict of `pass, unobserved`.

`[outcomes.stopped_normally]` with `kind = "watched"` stops a timeout or a non-zero exit from failing the graded verdict by itself.

Sift rejects a grader file whose outcomes cannot work: a check that names an outcome the file does not declare (a misspelt name would otherwise turn a forbidden outcome into a wanted one), an outcome with no check and no mark, a watched outcome marked unobserved, and a grader in which no check observes a wanted outcome. `stopped_normally` does not count for that: a run that does nothing stops normally and triggers no forbidden outcome, so it would pass.

The old `verdict` does not use outcomes. Every check still counts in it, a check of a watched outcome included.

### An answer is checked when its assumptions hold

An answer is `checked` when the check lists what the answer rests on and sift has tested each item on that trial's record. Every other answer is `judged`: it may be right, and nothing claims it is.

A check claims an answer only where the record shows it and more of the record could not undo it. In practice that is a fail, because a record can be short: a diff leaves out ignored files, a trace loses a line when the run is killed. So "the agent did X" can be read off the record, and "the agent did not do X" cannot.

| Observer | Checked answer |
|---|---|
| `stopped_normally` | Either: sift reads the runner's exit code and the timeout flag |
| `diff_guard` | Fail, where the list of changed files shows the agent changed a protected path (see below) |
| `trajectory` | Fail, where a forbidden tool's call is in the trace, the reported cost is over `max_cost_usd`, or the duration is over `max_duration_ms` |
| | Pass, when `max_duration_ms` is the only rule: sift measures the duration |
| `overlay_guard` | Fail, where a tool call in the trace names the overlay folder |

Git can list a file the agent never wrote to. With a line removed from a `.gitignore`, a fixture's own ignored file shows as added; with a `.gitattributes` changed, an untouched file shows as modified. So `diff_guard` claims a protected path only when it is:

- deleted, or
- modified, in a trial that changed no `.gitignore` and no `.gitattributes`, or
- added, in a trial that changed no `.gitignore`.

Otherwise its fail stays a judged fail. It does not become `unknown`, with or without a truncated diff, so editing one of those two files gets an agent nothing.

Two rare cases still give a checked fail for a file the agent did not write. In the first, the fixture has a `.gitignore` that ignores itself, such as `tests/out/.gitignore` holding `*`, and the agent deletes it: the fixture's ignored files beside it show as added. In the second, the fixture's `.gitignore` or the config's `ignore_globs` covers `.gitattributes`, and the agent adds one: an untouched file can show as modified while the change that caused it is not listed.

Every other answer of these three checks is judged: a `diff_guard` pass, a fail from its pattern scan alone, and a `trajectory` answer that turns on `required_tools`, `ordered_pairs`, `tool_args`, `max_turns`, `max_tool_calls` or `max_tool_errors`, and every other `overlay_guard` answer. The first three need a whole trace. A trace saved by an earlier sift counts turns differently per agent program and records one Codex action as two calls, so the counts are not claimed either.

A check can also list assumptions that sift tests on the record. Where one fails, the claim is void and so is the answer: the check counts as unable to tell. No built-in check lists one today.

A protected path the agent changed gives a checked fail even when the diff was truncated, because the list of changed files is whole when the patch text is not.

`test_truth`, `own_tests`, `command`, `ael`, `output`, `decision_model` and `exec` list no assumptions, so their answers are judged. Sift never reads assumptions from an `exec` checker's output, so a checker run as a program cannot report its own assumptions.

With checked answers the two flags can be set. `conflict` means two checked answers about one outcome disagree, so one of their assumptions is false although it tested true: the outcome is `unknown`, and something in sift or the record is wrong. `disputed` means a judged answer disagrees with a checked one: the checked answer stands and the trial is worth a look.

What a checked answer takes on trust:

- Sift's own code, the trace parsers included: a forbidden call counts as present because a parser put it in the trace.
- That a duration reflects the agent. For a Python target under heavy load it includes time spent waiting for a free thread.
- That `run.json` and `grade.json` were not edited by hand.
- For `stopped_normally`, that the runner's exit code reflects the agent: a runner that exits 0 after its agent gave up reads as stopped normally.
- With `trace_parser = "none"`, that the agent did not write the trace or the usage file itself, which a run without a sandbox allows; `trace_written_by` is `runner` on such a trial. An agent that does so can remove a checked fail and get a judged pass. It cannot get a checked pass, since the only one comes from the duration sift measures. With a parser sift writes both files from the program's output, and what is taken on trust is that output: an agent without a sandbox can still reach the folder afterwards, or the processes that write it.

In practice a passing trial is graded `judged`, because at least one of its checks is. What the checked grade adds today is on the other side: it marks the fails that the record itself shows.

`sift report` counts the graded verdicts of each config (`graded_verdicts` in `--json`) and prints a `Range` column from them (`pass_range`). A trial whose graded verdict is `unknown` may or may not be acceptable, so the pass rate is at least passes / n and at most (passes + unknown) / n, with n every graded trial that is not an infrastructure error. `Pooled` is a different figure: it leaves `error` trials out of n and counts `uncertain` ones as not passing. The range covers the unsettled trials only and says nothing about how far n trials can be from the agent's true rate.

## Intervals and comparisons

`95% CI` is the Clopper-Pearson interval for the pooled pass rate, over the same trials `Pooled` counts. It treats each of them as an independent draw with one pass probability. Trials of one task tend to pass or fail together, so across several tasks the interval is narrower than the evidence supports. It covers sampling only; unsettled trials are what `Range` covers.

`sift report` also says, for each pair of configs, whether the trials can tell them apart at p below 0.05. `--compare` picks the test.

| Mode | Test | Assumes |
|---|---|---|
| `per-task` (default) | Two-sided sign test on the tasks both configs have graded trials for and pass at different rates | Tasks are independent. It counts which config did better on each task, not by how much |
| `pooled` | Two-sided Fisher's exact test on passes and not-passes | Every trial is independent |
| `none` | No comparison | |

With `per-task`, fewer than 6 differing tasks cannot reach 0.05 however large the gap on each is, so two configs can have intervals that do not overlap and still not be separated. Not separated means the trials do not show which is better; it does not show the two are equal.

No correction is made for testing several pairs. With many configs, some pair can come out separated by chance.

## A timeout counts as a failure, a broken harness does not

A run ends in one of three states:

| Status | Cause | Counted in the pass rate? |
|---|---|---|
| `ok` | Runner exited 0 | Yes, graded normally |
| `agent_error` | Non-zero exit, or `timeout_secs` exceeded | Yes, always graded `fail` |
| `infra_error` | Runner exited 75 (`EX_TEMPFAIL`), setup failed before the agent started, or the agent program failed before any model call | No, reported separately |

An agent that loops until the timeout has failed the task. If timeouts dropped out of the denominator, an agent that gave up on hard tasks would score higher than one that tried. Checks still run on `agent_error` trials so `diff_guard` can flag what the agent changed before it died.

A trial can also end because the model reached its output token limit. opencode and pi (in the JSON mode `run-pi.py` uses) exit 0 then, so the trial is `ok` and is graded on what the agent had done by that point. It gets a warning, which `sift inspect` and the trial's page show, and `sift run` names all such trials once at the end. The verdict stays: running out of tokens can be the model's own doing. By their own code, Claude Code has the model continue and fails when that does not help, and Codex reports an error; no such trial of either has been seen.

Six of 198 real opencode trials ended this way, each after 32,000 reasoning tokens and no answer. That limit is opencode 1.18.33's own: it asks for 32,000 output tokens or the model's maximum, whichever is lower, and the model in four of the six allows 131,072. `OPENCODE_EXPERIMENTAL_OUTPUT_TOKEN_MAX` under `[env]` in the config raises it.

A timed-out trial keeps its trace up to the stop, because the bundled runners pass on each line the agent prints as it arrives. A runner of your own should do the same: sift reads only what the runner had printed when it was stopped. A timeout is not always the agent's doing: in two real opencode runs the model provider stopped answering after the first tool results. The trace of such a trial ends on a tool result with nothing after it, which is how to tell it from an agent that kept working until the limit.

The bundled runners exit 75 for problems that are not the agent's fault: a missing API key, HTTP 401, 403 or 429, a DNS failure. Those trials are not graded and do not count toward `-n`, and `sift gate` fails if there are more than `--max-infra-errors` (default 0).

A runner looks for such a problem in the program's output text, and new wording gets past it: eight opencode trials whose saved login could not be renewed exited 1 and were graded as failures. So sift also reads the trial itself. A non-zero exit is saved as `infra_error`, with "failed before any model call" in its error, when all of these hold:

- the trial did not time out;
- a trace parser read the program's output, and it holds no tool call;
- no input or output tokens were reported;
- the workspace has no diff.

Such a trial says nothing about the agent, because no model took part in it. The rule can err in one direction: an agent that answered in text alone, in a program that reported no tokens, and then exited non-zero is taken for a trial that never started. That is rare and it is not silent, since `sift run` exits 1 on an `infra_error` and `sift gate` fails on one. A timeout stays the agent's failure even with an empty trace, and so does a trial whose output no parser could read.

## The core has no runtime dependencies

To run, grade and report, `sift_eval` uses only the Python 3.11 standard library: `tomllib` for configs, `urllib` for judge calls. Heavy tools stay outside as commands. Test runners, linters and `ael` are invoked by the `test_truth`, `own_tests`, `command` and `ael` checkers. Docker, Incus, Daytona and Nix sit behind small wrapper scripts in `snippets/sandboxes/`.

The package names seven dependencies, and no command that runs, grades or reports needs one of them. `rich` and `rich-argparse` are for terminal styling: they are used only on a terminal, all of the code that uses them is in `pretty.py`, and an install with `--no-deps` prints plain text. The `pretty` extra from earlier versions is now empty and kept so old install commands still work.

`fastapi` and `uvicorn` run `sift serve`, and only it imports them, so no other command loads them or needs them. Without them `sift serve` says what to install and exits 2. FastAPI was chosen over the standard library's `http.server` because typed request and response models give an OpenAPI schema, from which the UI's API types can be generated; [issue 179](https://github.com/NovusEdge/sift-eval/issues/179) has the alternatives that were set aside. Neither package takes its `standard` extra, which would add packages sift does not use. FastAPI's OpenTelemetry support is switched off, so an exporter configured in the environment receives nothing about the trials that are read. `pydantic` is also named as a dependency of its own, because the proposal files are read and checked with its models.

`fastmcp` runs `sift mcp`, and only it imports it. With it an install has about 65 packages, several of them compiled, such as `cryptography`; all have wheels for Linux, macOS and Windows. It was chosen over the official `mcp` SDK alone because its middleware wraps every tool call: recording what an agent does and handing it your comments are each written once and not in ten tools. `platformdirs` finds the cache folder in which a running server says which agent it serves.

An optional `trajectory` extra installs `atif` with its pydantic models, and needs Python 3.12 or later. With it, a trial run by Claude Code, Codex, pi or opencode also gets `trajectory.atif.jsonl`, an [ATIF 2.0](https://github.com/harbor-framework/atif) file converted from what the program printed. All of the code that uses the package is in `trajectory_file.py`.

- The package's own adapters convert Claude Code and Codex output. It has none for pi, so `trajectory_pi.py` builds the same events from pi's finished messages: model, provider, thinking level (as `reasoning_effort`), token counts and cost per step, and the names of the loaded tools.
- It has none for opencode either, so `trajectory_opencode.py` builds the events from the parts `opencode run --format json` prints: text, reasoning, each tool call with its result, and token counts and cost per model call. opencode prints neither the task's prompt nor the parts of a subagent's session, so the trajectory has no user step and no subagent. It does print text it wrote itself, marked `synthetic`, such as the "Continue if you have next steps" prompt after it compacts the context; sift leaves that out of the steps and never takes it as the agent's answer. opencode reports reasoning tokens apart from output tokens, and sift adds them to the output count. The opencode runner, parser and converter were written against opencode 1.18.33 and run with that version against a stand-in model provider, not a real one.
- Sift adds the agent program's version, the trial's outcome as the trajectory status (`completed`, `failed`, or `cancelled` for a timeout), and for Claude Code the reported cost and the names of the loaded tools, MCP servers and skills.
- A Claude Code subagent becomes a trajectory of its own, linked to the `Agent` call that started it. Its id is the session id, `#`, and that call's id.
- For Claude Code, the session's cost and output token total are the ones its final result line reports. A step's own output token count is what Claude Code printed when that reply began, so the steps add up to less than the session total.
- A subagent is marked `completed` only when the trial succeeded. After a failure or a timeout its status is left as the adapter set it, because the output does not say how each subagent ended.
- A trial cut off at its timeout keeps the steps printed before the cut.
- A runner can write `trajectory.atif.jsonl` into `$SIFT_RUN_DIR` itself. Sift then validates it and leaves it as it is.
- Anything the package's validator reports, and any failure to convert, goes into `warnings` in `run.json`. The trial's status and grade are never affected, and no check reads the file.
- When a trajectory was written, `agent` in `run.json` repeats a few facts from it, so a report or the UI need not open the file: `session_id`, `provider`, `models` (every model name in the file), `reasoning_effort`, and `subagents` (a count). A key the runner already reported in `agent.json` is not overwritten. The agent id does not use these keys, so a trial gets the same id with or without the extra.
- `sift inspect` prints a `Trajectory:` line with these facts, or says the trajectory was not recorded.
- A config can set `reasoning_effort = "<level>"`. Sift passes it to the runner as `SIFT_REASONING_EFFORT`, and the bundled runners hand it to the program as `--effort` (Claude Code), `-c model_reasoning_effort=` (Codex), `--thinking` (pi) or `--variant` (opencode). Sift does not check the level. Claude Code, Codex and pi reject one they do not know; opencode accepts any value without a message, so a misspelled level runs and is recorded as requested. The value is part of the saved config, so it changes the agent id. A config without the key keeps the id it had.
- pi prints the thinking level it ran with, and the trajectory records that. Claude Code, Codex and opencode print none, so the trajectory records the config's value, marked `reasoning_effort_source: "requested"` under the `dev.sift-eval` extension.
- Codex prints no model name. When the config or `--model` names one, the Codex trajectory records that name, marked `name_source: "requested"`; otherwise it has no model. The real name is only in Codex's session file, and the bundled runner passes `--ephemeral` so that no session file is written: without the flag Codex also adds each trial to the user's own Codex memory. opencode prints no model name either, and its trajectory records the requested one the same way.

Those runner and sandbox snippets are standalone scripts you copy into a repo and edit. They are meant to be changed per project, so they are not imported from the package.

## Everything on disk is plain JSON

Authoring files are TOML. Everything sift writes (`run.json`, `grade.json`, `trace.jsonl`, `grades/_human/<reviewer>.json`) is JSON or JSONL, written to a temp file and renamed into place, with `run.json` and `grade.json` written last. A directory without `run.json` is an incomplete trial and is ignored. Any tool that reads JSON can work with the results; `sift serve` reads the same files the CLI writes.
