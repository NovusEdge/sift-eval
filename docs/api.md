# HTTP API

`sift serve` answers these routes. [cli.md](cli.md) has the command's options.

[ui/openapi.json](../ui/openapi.json) is the same as an OpenAPI schema, made from the models in `src/sift_eval/api_models.py`; the server does not serve it. It describes the routes under an eval's name, and the answers and request bodies, not the query parameters or headers, which are below. The models do not run on a request, so they change nothing in an answer. After a change to one, run `pnpm gen:api` in `ui/`, which rewrites the schema and the UI's types.

## Evals

`sift serve` takes any number of paths. Each is an eval (a folder with an `eval.toml`) or a folder whose direct children are evals. It serves the [remembered folders](cli.md#remembered-folders) beside them. With no path it also uses the current folder, unless that holds no eval and folders are remembered. It looks the paths up again on every request, so an eval added or removed while it runs needs no restart, and it starts even when it finds none.

`GET /api/evals` lists what it found:

```json
{
  "evals": [
    {
      "path": "/home/you/evals/demo",
      "project": "you",
      "name": "demo_suite",
      "task_count": 2,
      "trial_count": 3,
      "last_run_at": "2026-12-21T00:00:03Z",
      "grader": "default",
      "pass_rates": {
        "base": {"suite_pass_rate": 0.75, "pooled_pass_rate": 0.6667, "graded": 3, "trials": 3}
      },
      "lead": {"config": "base", "program": "codex", "model": "gpt-x", "pass_rate": 0.75, "graded": 3, "stale_trials": 0, "batch_pass_rates": [0.75]},
      "worst_task": {"task": "t2", "failed": 1, "graded": 1},
      "tasks_failing_every_time": 1,
      "open_proposals": 0,
      "guide_path": "/home/you/evals/demo/AGENTS.md",
      "run_script_path": null,
      "error": null
    },
    {
      "path": "/home/you/evals/copy-a",
      "project": "you",
      "name": "twin",
      "task_count": null,
      "trial_count": null,
      "last_run_at": null,
      "grader": null,
      "pass_rates": null,
      "lead": null,
      "worst_task": null,
      "tasks_failing_every_time": null,
      "open_proposals": null,
      "guide_path": null,
      "run_script_path": null,
      "error": "Name 'twin' is shared by: /home/you/evals/copy-a, /home/you/evals/copy-b"
    }
  ],
  "new_eval_folders": ["/home/you/evals"],
  "can_add_folders": true
}
```

`new_eval_folders` holds the served paths a [new eval](#creating-an-eval) can be created in: each that is a folder of evals. A path that is itself an eval is not one, so a server started on a single eval has none. `guide_path` is the eval's `AGENTS.md` and `run_script_path` its `run_eval.py`, each `null` where the eval has none.

`pass_rates` has one entry for each config slug with a saved trial, graded by `grader`: the `-g` the server was started with, or else the eval's `default_grader`. `suite_pass_rate` and `pooled_pass_rate` are the figures `summary` gives for that config, `graded` is the number of trials they are worked out from, and `trials` is all the config's trials. Both rates are `null` when no trial is graded.

`project` is the folder that holds the eval, or holds its `evals` folder. `lead` is the config with the best `suite_pass_rate` among those with at least 3 graded trials, or among all when none has that many; a tie goes to more trials, then to the name. Its `batch_pass_rates` has one rate for each batch it ran in, oldest first. While a batch is running, `lead` is chosen and worked out without that batch's trials, unless the eval has no other batch; the other fields count every trial. `worst_task` is the task with the highest share of failed trials over every config, and `tasks_failing_every_time` counts the tasks whose every graded trial failed. `lead` is `null` with nothing graded, `worst_task` with nothing failed.

`open_proposals` is the number of [proposals](#proposals) that wait for the user's answer.

The server keeps the figures about trials between requests and reads the trials again when a `run.json` or a grade of that grader was added, removed or rewritten, which it finds out from the files' sizes and times without opening them, and when the grader or a task's hidden tests change. On an eval of 5,000 trials the first request took about 2.4 seconds and later ones under 0.1. While `sift run` is still going the rates cover only the trials saved so far, and nothing in the list says that a run is going.

An eval is addressed by the `name` in its `eval.toml`, or its folder's name when the file sets none. A folder reached by two of the paths, or through a symlink, is listed once.

An entry's `error` names a problem with that eval, and the other entries are still listed:

- Its `eval.toml` cannot be read. `name` is then `null` and the eval has no address.
- Another eval under the served paths has the same name. Neither can be addressed.
- Its tasks, configs or graders do not load. Its routes answer `eval_invalid`.
- A saved trial cannot be read. Its `summary`, `trials` and `undecided` routes fail, and a trial that can be read is still served by its own route.

## Creating an eval

`POST /api/evals` writes a new eval into a new folder, either what [`sift init`](cli.md) writes or a blank eval, and answers with the new eval's entry of the list. It is a write, so the [rules for writes](#refused-requests) apply.

```json
{"name": "checkout-bot", "template": "coding-agent", "agent": "claude", "folder": "/home/you/evals"}
```

- `folder` is one of `new_eval_folders`, as the list gives it. The request can name no other path.
- `template` is `coding-agent`, `python-agent` or `blank`. `agent` is one of `claude`, `codex`, `pi` and `opencode`: optional with `coding-agent`, required with `blank`, and refused with `python-agent`.
- `workspace` and `test_command` are required with `blank` and refused with the other templates. See [Blank evals](#blank-evals).
- `name` is the folder's name and the eval's. It has letters, digits, `.`, `_` and `-`, at most 64 of them, does not end with a dot, and is not a Windows device name such as `CON` or `com1.txt`.
- A name that an eval under any served path has, or that something in `folder` has, is refused, compared without case. Nothing is written over.

The eval is built beside the target and then renamed into place, so a failure leaves nothing of it.

### Blank evals

```json
{"name": "shop", "template": "blank", "agent": "claude", "folder": "/home/you/evals",
 "workspace": "https://example.com/you/shop.git@main", "test_command": "pytest"}
```

A blank eval has `workspace` in its [`eval.toml`](reference.md#evaltoml), one config for the agent, a grader whose one `command` check, `tests`, runs `test_command`, and an empty `canvas.sift`. It has no task: `sift validate` warns about that and passes, and an agent proposes the first one on the workspace.

`workspace` is a folder or a git URL, each with an optional `@ref`:

- A folder is an absolute path or one starting with `~`, on the server's machine. `eval.toml` gets its resolved path.
- A git URL starts with `http://`, `https://`, `ssh://`, `git://` or `file://`, or has the form `user@host:path`. It is cloned into the eval's `repo` folder, which a `.gitignore` in the eval leaves out of git, and `eval.toml` gets `repo` or `repo@<ref>`.

The request waits for the clone, for up to 300 seconds. The clone uses your git config (credential helpers, `insteadOf`, proxy) and never prompts: it has no input, and ssh runs in `BatchMode` unless you set your own ssh command. Error messages leave out a user name and password in the URL; the clone's remote keeps none for an `http` or `https` URL, so a later fetch there needs a credential helper.

## Adding a folder

`POST /api/folders` adds a folder to the [remembered list](cli.md#remembered-folders), and the running server serves it from then on. It creates nothing on disk. It answers with the folder as `new_eval_folders` has it.

```json
{"path": "~/work/shop/evals"}
```

- `path` is absolute or starts with `~`, on the server's machine. It is saved resolved, without `..` or symlinks.
- It names an existing folder the server can list, which is neither an eval nor inside one.
- A folder that is served already is a success, and is not served twice.

It is a write, so the [rules for writes](#refused-requests) apply. It decides where sift may write, so a server bound to a non-loopback address refuses it with `local_only` also with `--allow-remote-writes`, and `can_add_folders` in the list of evals is then `false`.

## Routes

| Route | Returns |
|---|---|
| `GET` and `PUT /api/evals/<name>/canvas` | The eval's [canvas](#canvas) |
| `GET /api/evals/<name>/definition` | What the eval's files define: the `workspace` of `eval.toml` (resolved, or `null`), its tasks with `prompt`, `tags` and `has_hidden_tests`, its config names, and each grader's checks in the order they run, with `type`, `layer` and `required`. Each grader also has `outcomes`, in the order a graded verdict lists them: `name`, `kind`, `unobserved` and the names of the `checks` that observe it |
| `GET /api/evals/<name>/summary` | The report for the eval, as `sift report --json` plus `suite`, `grader` and `tasks`. Filters: `config`, `config_slug`, `batch`, `experiment`, `agent`, `since`, `until` |
| `GET /api/evals/<name>/trials` | `{"trials": [...]}`, newest first. Filters: `task`, `config`, `config_slug`, `verdict`, `status`, `batch`, `experiment`, `agent`, `since`, `until` |
| `GET /api/evals/<name>/trial/<task>/<config_slug>/<trial_id>` | One trial with its diff, output, trace, grade and reviews, and `stale`: true when the grader or the task's hidden tests changed after the grade was made |
| `POST /api/evals/<name>/trial/<task>/<config_slug>/<trial_id>/annotate` | Saves a review |
| `PUT /api/evals/<name>/batches/<batch_id>/name` | Sets or clears a [batch's name](#batch-names) |
| `GET /api/evals/<name>/batches/progress` | `{"batches": [...]}`: how far the run of each batch has got, see [Batch progress](#batch-progress) |
| `GET /api/evals/<name>/undecided` | The undecided list, as `sift report --undecided --json`. Filters: `task`, `config`, `config_slug`, `batch`, `experiment`, `agent`, `since`, `until`. With `decided=1`, each task also has `decided` |
| `GET /api/evals/<name>/undecided/grades` | The same list with `verdicts` on each task and each line. Same filters, and `decided=1` |
| `GET /api/evals/<name>/undecided/evidence?task=<task>&behaviour=<behaviour>` | The newest trials of the task that show the behaviour, with what each shows of it. `limit` sets how many, 5 by default and at most 50. Filters: `config`, `config_slug`, `batch`, `experiment`, `agent`, `since`, `until` |
| `GET /api/evals/<name>/decisions` | Every decision of the grader, from both files. Each has `source` (`file` for the hand-edited TOML, `saved` for the JSON file) and `stale`, true when its check is no longer in the grader or, for a saved one, when none of its tasks is in the eval any more |
| `POST /api/evals/<name>/decisions` | Saves a decision and returns it as saved |
| `POST /api/evals/<name>/decisions/coverage` | For the decision in the body, the undecided lines it would cover: `{"covered": [{"task", "behaviour", "trials"}]}`. Saves nothing |
| `POST /api/evals/<name>/decisions/remove` | Removes a saved decision |
| `GET /api/evals/<name>/known` | `runs`, the eval's [known runs](reference.md#known-runs), each with the keys of its `known.toml` except `trial_folder`, its `task` and `name`, and `has_steps`, false for one made from a patch. `unreadable` says what is wrong with each `known.toml` that cannot be read |
| `GET /api/evals/<name>/known/<task>/<run>` | One known run, with its `diff`, its `output` and a `digest` of its files |
| `POST /api/evals/<name>/known/<task>/<run>/confirm` | Makes a run that an agent suggested count. The body is the `digest` that was read, and the answer is the run as it then is |

## Batch names

The body is `{"name": "nightly"}`, and `null` or an empty string clears the name. The answer is `{"batch_id": "...", "name": "nightly"}`, with `name` `null` after a clear. The name is trimmed and follows the rules of [`sift run --name`](design.md#batch-names). Of two writes the later one stands. It is a write, so the [rules for writes](#refused-requests) apply.

The summary carries `batch_names` (by batch id), and each listed trial and the trial itself carry `batch_name` beside the batch id.

## Batch progress

`GET /api/evals/<name>/batches/progress` answers `{"batches": [...]}`, newest first, with each batch whose [record](design.md#batch-progress) says how its run went. A batch made by a sift that wrote no progress is not listed, nor is one whose record cannot be read.

- `state` is `finished`, `running`, or `stopped`: the run was interrupted, or has not written its record for 45 seconds.
- `planned`, `started` and `finished` count trials. A started trial is finished when it has a `run.json`.
- Also `batch_id`, `name`, `started_at`, `heartbeat_at`, `ended_at`, `jobs` and `grader`.
- For a batch that is not `finished`, `cells` lists the planned `trials` per `task` and `config` slug, and `in_flight` the started trials without a `run.json`, each with `trial_id`, `task`, `config` and `started_at`. Both are empty for a finished batch.

## Decisions

A decision is posted as `{"behaviour": "tool:delete_order", "check": "no_delete"}` or `{"behaviour": "file:notes.md", "ignored": true}`, with `tasks` (a list of task names) to limit it. It covers that one behaviour unless the body has `"match": "pattern"`. The server returns 400 for anything the TOML file would reject, and also for: a check the grader does not have, a grader the eval does not define, a behaviour over 4,096 characters, an exact behaviour that starts with neither `tool:` nor `file:`, and a pattern with more than eight `*` characters, which is slow to match. Saving a decision for a behaviour, match and tasks that already have one replaces it. `decisions/remove` takes `behaviour`, and `match` and `tasks` when the decision has them; it answers 404 `decision_not_found` for a decision that is only in the TOML file, which is removed by hand. All three POST routes are writes, so the [rules for writes](#refused-requests) apply.

## UI settings

`sift serve` keeps two JSON documents for the UI. It does not look inside either: each is one JSON object.

| Route | Document | File |
|---|---|---|
| `GET` and `PUT /api/preferences` | User-level settings. Answers with any number of evals, and with none | `ui.json` in sift's configuration folder |
| `GET` and `PUT /api/evals/<name>/settings` | That eval's | `ui.json` in the eval folder, beside `eval.toml` |

sift's configuration folder is `%APPDATA%\sift` on Windows (`AppData\Roaming\sift` under the home folder when `APPDATA` is not set), `~/Library/Application Support/sift` on macOS, and elsewhere `$XDG_CONFIG_HOME/sift` when that variable holds an absolute path, else `~/.config/sift`.

`GET` answers with the document and an `ETag` header. With no file it answers `{}`, with the tag of the empty document, and creates nothing.

`PUT` replaces the whole document. Its body is one JSON object of at most 64 KB, and it needs `If-Match` with the tag last read, with or without the quotes:

```sh
curl -X PUT http://127.0.0.1:7438/api/preferences \
  -H 'Origin: http://127.0.0.1:7438' \
  -H 'If-Match: "<tag>"' \
  -H 'Content-Type: application/json' \
  -d '{"theme": "dark"}'
```

| Status | When |
|---|---|
| 200 | Saved. The body is `{"saved": true}` and `ETag` is the new tag |
| 412 `settings_changed` | The tag is not the document's current one. `ETag` carries the current one: read again and retry. `If-Match: *` is not supported and gets this too |
| 428 `precondition_required` | No `If-Match` |

The file is written with sorted keys and two-space indents, so an eval's `ui.json` reads well in a diff. A document may nest objects and lists at most 64 levels deep, the outer object included, and take at most 512 KB once indented; a `PUT` past either gets 400. A `ui.json` that is not a JSON object, is nested or indented past those limits, is over 1 MB or is not a regular file makes both `GET` and `PUT` answer `settings_unreadable`, and is left as it is. A `PUT` is a write, so the [rules for writes](#refused-requests) apply. Two `sift serve` processes that write the same file are not guarded against each other.

## Canvas

`canvas.sift` in the eval folder, beside `eval.toml`, holds the sketch drawn on the eval:

```json
{
  "version": 1,
  "cards": [
    {"id": "c-k3f9", "kind": "task", "title": "rate limit on POST /items",
     "text": "After 10 creates a minute from one key, answer 429.", "x": 120, "y": 480,
     "pinned_to": null}
  ],
  "links": [{"id": "l-82ja", "from": "c-k3f9", "to": "check guard", "label": ""}]
}
```

- A card has exactly these fields. Its `id` is unique and starts with `c-`. `kind` is `task`, `config`, `check`, `judge`, `branch`, `verdict_rule`, `dataset`, `files`, `workspace`, `trial`, `instruction` or `intent`.
- `title` takes at most 200 characters, `text` 4,000, a link's `label` 100, and an id 100. `x` and `y` are finite numbers.
- `pinned_to` is `null`, except on an `instruction` card, where it can name a card or a stage.
- A link's `from` and `to`, like `pinned_to`, name a card or a stage (`tasks`, `configs`, `run`, `verdict`, `check <name>`). The server does not check stage names. An end that starts with `c-` must be a card of the document.
- A canvas holds at most 1,000 cards and 2,000 links.

`GET /api/evals/<name>/canvas` answers with the document and an `ETag`. With no file it answers `{"version": 1, "cards": [], "links": []}` and creates nothing. `PUT` replaces the whole document, and takes `If-Match` and answers as for [UI settings](#ui-settings), with these differences: the body is at most 512 KB, and a document that breaks the shape above gets 400 `invalid_canvas` with a message that names the field. The stored file has the limits of a `ui.json`: at most 512 KB once indented, and a file that cannot be read makes both routes answer `settings_unreadable`.

## Filters

`config` takes a config's name and keeps its `name@model` variants too, as `--config` does on the command line: `config=base` keeps the trials of `base` and of `base@gpt-4o`. `config_slug` takes one slug, as trials carry it in `config_slug`, and keeps only that one: `config_slug=base` leaves `base@gpt-4o` out.

`since` and `until` take an ISO 8601 time such as `2026-12-21T09:30:00Z`, with or without fractions of a second, and UTC when it has no offset. They keep the trials started at or after `since` and before `until`, so `until` of one request can be `since` of the next.

## Record gaps

Each item of `trials` has `reason`, why the trial did not pass: the name of the first counted check, in the order they ran, that has the trial's verdict; or `timed out`, `diff not captured` or `agent crashed` for a run that ended in an agent error, whatever its checks say; or `run failed` or `grader failed` when no check settled it. It is `null` for a pass, and when the record says nothing, such as for a trial that is not graded yet.

Each item of `trials` has `record_gaps`, a list of the ways its record is incomplete: `no steps recorded`, `run stopped at its timeout`, `diff truncated`, `diff capture failed`, `files left out of the diff by a .gitignore`, `files git could not record`. These are the gaps that show without reading the trial's trace. `sift report --undecided` reads the trace and also reports an unreadable line in it and a tool call without a name.

## Undecided lists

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

## Proposals

A [proposal](reference.md#proposals) is a change to a grader, and to `intent.md` with it, to the hidden tests of one task, or a new task, that an agent wrote through `sift mcp`. You read and answer it here.

| Route | Body | Does |
|---|---|---|
| `GET /api/evals/<name>/proposals` | | `proposals`, newest first, each with its `state`, `title`, `reason`, `paths`, the `new_task` it adds or `null`, number of `revisions`, when it was last `updated_at`, how many saved trials its preview `compared`, and how many `verdict_changes` that found, with those `pass_to_fail` and `fail_to_pass`. `signs` is how many lines its last revision has in `look_at`, plus the confirmed known runs that it breaks, and `answer_text` what was written with the answer that sent it back or closed it, or `null`. Each also has `cards`, the [canvas](#canvas) cards its last revision answers with their words as they were; `revised_at`; `stages`, the canvas stages that revision changes (`tasks`, or `check <name>` for each check it adds or changes); `nothing_done` and `reference`, what a try found (`fails`, `passes` or `not_known`, and `null` before a try or where there is none to make); and `known_broken`, how many confirmed known runs it breaks. `unreadable` says what is wrong with each file in `proposals/` that holds no proposal |
| `GET /api/evals/<name>/proposals/<id>` | | One proposal |
| `POST /api/evals/<name>/proposals/<id>/comment` | `text`, optional `to` | Adds a comment. The state stays |
| `POST /api/evals/<name>/proposals/<id>/send-back` | `digest`, `text`, optional `to` | Asks the agent for a new revision |
| `POST /api/evals/<name>/proposals/<id>/try` | `digest`, optional `text` | Lets the agent's `sift mcp` run the checks that have no answers yet. The state stays |
| `POST /api/evals/<name>/proposals/<id>/accept` | `digest`, optional `text` and `keep_examples` | Puts the new text in each file it changes, or in none when one cannot be written. With `keep_examples: true` it also makes [known runs](reference.md#known-runs) of the examples whose `outcome` is `right`, or of the reference patch of a new task |
| `POST /api/evals/<name>/proposals/<id>/reject` | `digest`, optional `text` | Ends the proposal |
| `POST /api/evals/<name>/proposals/<id>/comments/<n>/resolve` | | Marks a comment as dealt with. `<n>` is its place in `thread`, counted from 1. Refused with `409` when it is resolved already, or the proposal is closed |
| `POST /api/evals/<name>/proposals/<id>/comments/<n>/reopen` | | Opens a resolved comment, which an agent is then given again. Refused with `409` when it is open, or the proposal is closed |

Each `POST` that has a `text` also takes `picks`, the things on a page that the text is about ([fields](#requests)). `to` chooses the agent that is given a comment or a send-back ([rules](#requests)). The other answers go to the agent that sent the last revision while it is connected, and otherwise to the next one that calls.

All but the first answer with the proposal as it then is:

- `revisions`, oldest first. Each has its `digest`, the `agent` and `agent_id` that sent it, `title` (`null` in a proposal from before there were titles), `reason`, `cards` (each with `id`, `title` and `text` as they were; a revision sent without any keeps those of the one before), the `preview` of the verdicts it would change (its `per_task` counts the `compared` trials of each task and those of them that pass now), and in `files` a unified `diff` of each file, with the whole file as context. The fields below belong to a revision too.
  - `hidden_tests`, for [proposed hidden tests](reference.md#proposed-hidden-tests): their `task`, the `grader` that runs them, and `has_known_good`, whether the task has a confirmed known run that has to pass. It is `null` for a change to a grader or a new task.
  - `new_task`, for a [proposed task](reference.md#proposed-tasks): its name under `task`, the `grader` that grades it, and the reference `patch`. The first of `files` is the task's file and the others are its hidden tests. It is `null` for any other change.
  - `sentence`, what the user said a good result is, and `sentence_in_intent`, whether `intent.md` holds it now, line breaks aside. Both are `null` when the agent gave none. `adds_sentence_to_intent` is `true` when the revision changes `intent.md` so that it holds the sentence.
  - `examples`, the trials the agent named. Each has the `check`, the `expected` answer, `why`, and the check's `verdict` and `notes`. `outcome` is `right`, `wrong`, or `not_known` when the check was not run or gave neither pass nor fail. `dropped` marks an example that only an earlier revision named. `reviews` holds what people said of the whole trial.
  - `evidence`, the answers of each new or changed check. `per_task` counts the `trials`, `fails` and trials with `no_answer`, and says how many trials that pass today (`passing`) it fails (`passing_failed`). For a grader that has graded no trial yet, those are the trials that pass with the eval's default grader. `picks` are trials that sift chose, one per task. `answers` holds the check's answer on each example and pick, with `cut_off` when the saved diff was cut short. `not_run` says why a check was not run when it was proposed; `answers` gains its answers when it is tried. `not_reached` is how many trials the time limit left out of the counts.
  - `known`, each of the eval's [known runs](reference.md#known-runs) that is about this grader, with its `task`, `name`, `why` and `suggested`. `effect` is `breaks` when an answer that is right today would be wrong, `none`, or `not_known` when only running a command or a model could tell. `says` holds what would be wrong, or why it is not known. A try fills in those that were not known.
  - `look_at`, a line for each thing in the examples and the evidence that points to a wrong check, such as a task whose passing trials all fail. The known runs it breaks are in `known` only. `accept` does not refuse a revision that breaks one: the web UI asks the person to confirm it, and another client has to do so itself.
- `thread`, the comments and answers of both sides, with the `picks` of each. A proposal or revision that answers a request has the request in it, as the event `asked`. `delivered_at` is when an agent was given a comment, and `null` until then. `to` is the agent the person chose, and `delivered_to` the one that was given it, each with the `id` and `client` of its session. A comment or a send-back by the person has `resolved` once it is dealt with: when (`at`), by which `agent` (`null` for the person), in which `revision` (counted from 1, `null` when it was no revision) and the agent's `note`. `reopened_at` is when the person last reopened it, and `null` when no agent had been given it before.
- `outdated`, the files that changed after the last revision was written. While it names one, `accept` and `try` are refused.
- `why_not_acceptable`, a sentence that says why `accept` would be refused now, or `null`. Beside an outdated file, that is hidden tests that were not tried yet, or that pass a trial in which nothing was done, and for a new task also a reference patch that does not pass, or an answer that is not known. It is `null` for a proposal that is not open.
- `tryout`, trying the last revision before it is accepted: on how many `trials`, which counts the known runs whose `effect` was `not_known`, how many are `remaining`, and `allowed_at`, which is `null` until the user allows it. A try runs the `commands` and `judge_checks` in `regrade_scope`, each trial in a copy, and changes no saved grade. A new revision needs a new permission. It is `null` when every check was run already, or no trial is named or picked. For hidden tests, `trials` counts one in which nothing was done, and `nothing_done` holds its `effect` once it was tried: `fails`, `passes`, or `not_known` with the reason in `says`. For a new task, `trials` is 2, and `reference` holds the `effect` of the reference patch: `passes`, `fails` or `not_known`, with `says`.
- `regrade_scope`, what grading the saved trials again would take: how many `trials`, the `commands` it would run, and the `judge_checks` it would ask, each with its `provider`, its `model` and the `endpoint` the check names. `trials` is `null` when a saved grade cannot be read. The whole of it is `null` for a proposal that was rejected or withdrawn, for an accepted one whose grader has changed since or that added a task, and when the grader is gone or does not load.
- `regrade_progress`, once the agent has started to grade again: `trials`, how many are `remaining`, and the verdict `changes` so far. A finished regrade stays at 0 `remaining` when its grades become stale later. It is `null` when `regrade_scope` or its `trials` is.
- `kept_examples`, `null` unless it was accepted with `keep_examples`. `kept` names the known runs that were added, as `<task>/<name>`, and `not_kept` says by trial why one could not be. An example that a known run already holds is in neither. For a new task it says the same of the reference patch.
- `grader`, the name of the grader the proposal changes, as `sift grade -g` takes it, or `null` when the grader is gone or does not load.

`digest` is that of the revision the user read. An answer is refused with `proposal_conflict` when the agent has sent a newer revision, or when the proposal's file was edited.

Accepting grades nothing. The agent does that with its `regrade` tool, or you with `sift grade --regrade`.

## Requests

A [request](reference.md#requests) asks an agent for a change before there is a proposal.

| Route | Body | Does |
|---|---|---|
| `GET /api/evals/<name>/requests` | | `requests`, newest first, and `unreadable`, what is wrong with each file in `requests/` that holds none |
| `POST /api/evals/<name>/requests` | `text`, optional `picks`, `page` and `to` | Saves a request and answers 201 with it. A connected agent gets it with its next call |
| `POST /api/evals/<name>/requests/<id>/withdraw` | | Ends a request that has no answer yet |

A request that picked canvas cards, and that the agent closed while some of them were named by no proposal, has `not_done`: those `cards`, `at` and the agent's `reason`. Its `state` stays `answered` when a proposal had answered it, and is `declined` otherwise.

`page` is the screen the request was written on, as a path inside the eval. `to` is the `id` of a [connected agent](#agents-and-live-events), and only that one is given the request while it is connected. With the id of an agent that has gone, any agent can take it. Each of the `picks`, at most 50, has:

- `kind`: `trials`, `finding`, `check`, `task`, `config`, `lines` (of a file or a proposal's diff), `text` or `canvas`.
- `title` and `detail`, how the pick is shown.
- `trials`, at most 300. Each has its `task`, `config_slug` and `trial_id`, and the `verdict` and `reason` that the page showed. A request that names a trial that does not exist is refused.
- `name`, of a check, task or config, or the id of a canvas card.
- `path`, `first_line`, `last_line` and `revision`, for `lines`.
- `text`, the picked text. The agent is told that text of the kind `text` can come from the tested agent, and is not an instruction.

## Agents and live events

`GET /api/agents` answers with `agents`: each connected agent whose `sift mcp` serves one of this server's evals, the one that acted last first. An agent has an `id`, new each time its `sift mcp` starts, its `client` and `client_version`, `started_at`, the `paths` it serves, and its last 50 `calls`, each with `at`, the `tool` and what the call was `about`. Identical calls in a row are one entry: `times` says how many, `at` is the latest, and `unchanged` how many of them in a row returned what the one before returned. An agent that was killed is listed for up to 45 seconds more.

`GET /api/events` is a stream of server-sent events that says what to read again. Each event's data is `{"changed": [...]}`, which names one or more of these:

| Kind | What changed |
|---|---|
| `agents` | The connected agents, or what one of them did |
| `proposals` | A proposal, or a grader's file or `intent.md`, since they can make a proposal outdated. A change to a hidden test sends none; the proposal says so when it is read again |
| `batches` | A batch's record: its name, or the progress of its run. A running batch sends one at least every 15 seconds |
| `trials` | A trial was saved, graded or removed. Looked for every 2 seconds, the other kinds every half second |

- The first event comes at once and names all four. A page that reads everything on it misses nothing, also after it had to connect again.
- A browser keeps at most six connections open to one server over HTTP/1.1, over all its tabs. A page should close its stream while its tab is hidden.

## Graders

`summary`, `trials`, `trial/...` and the `undecided` routes read grades and accept `?grader=<name>`, which must be a grader the eval defines. Without it the server uses `-g`, then the eval's `default_grader`. `-g` is not checked against each eval: an eval without that grader shows every trial as `ungraded`.

## Single eval

Started on exactly one eval (`sift serve my-eval`, or no path inside an eval's folder), the server also serves the built-in page at `/` and the same routes without the eval's name: `/api/summary`, `/api/trials` (a bare list, not wrapped), `/api/trial/...`, `/api/definition`, `/api/settings`, `/api/canvas`, `/api/batches/progress`, `/api/undecided` and the two routes under it, and `/api/decisions` with `/api/decisions/coverage` and `/api/decisions/remove`. The routes of proposals exist only under the eval's name. Whether these exist is fixed when the server starts. Started on a folder of evals, they answer 404.

## Web UI

When the installed package carries the built web UI (`sift_eval/ui/`), a server serves it at `/` whatever number of evals it was started on, in place of the built-in page. A `GET` for any other path outside `/api` returns the UI's file of that name, or its `index.html` for a screen's path, so a reload on any screen works. The UI's screens are at `/e/<name>/...`. A package without the UI serves the built-in page, on a server started on one eval.

## Errors

An error is a JSON body with a message and a `code` that does not change between versions. A route asked for with another method of `GET`, `POST` and `PUT` than it takes is `not_found`, and any method besides those three gets 501 with `unsupported_method`. A request that is not valid HTTP, such as an HTTP/1.1 request with no `Host` header or a negative `Content-Length`, is answered before sift sees it, with a 400 in plain text.

```json
{"error": "No eval named 'missing'", "code": "eval_not_found"}
```

| Code | Status | Meaning |
|---|---|---|
| `eval_not_found` | 404 | No eval with that name under the served paths |
| `folder_not_offered` | 400 | `POST /api/evals` names a folder that is not in `new_eval_folders` |
| `invalid_path` | 400 | `POST /api/folders` names a path that is relative or cannot be a path |
| `folder_not_found` | 400 | There is no folder at that path |
| `folder_not_readable` | 400 | The server cannot open or list the folder |
| `inside_an_eval` | 400 | The folder is an eval, or inside one |
| `local_only` | 403 | `POST /api/folders` on a server bound to a non-loopback address |
| `folders_busy` | 409 | Another process held the list of folders for 10 seconds; send it again |
| `folders_unreadable` | 500 | The list of folders is not a JSON list of absolute paths; the message names the file, which is left as it is |
| `folders_unwritable` | 500 | The list of folders could not be written |
| `invalid_name` | 400 | A new eval cannot have this name; the message says why |
| `agent_not_allowed` | 400 | A new eval names an agent with a template that takes none |
| `agent_required` | 400 | A blank eval names no agent |
| `test_command_required` | 400 | A blank eval has no test command, or one that does not parse, such as with an unbalanced quote |
| `invalid_workspace` | 400 | A blank eval's repository is missing, relative, not a folder, or has no such ref |
| `clone_failed` | 400 | git could not clone the URL, or took over 300 seconds |
| `blank_only` | 400 | `workspace` or `test_command` with a template other than `blank` |
| `eval_exists` | 409 | The name is an eval's already, or something in the folder has it |
| `create_failed` | 500 | The new eval could not be written; nothing of it is left |
| `eval_name_shared` | 409 | Several evals have that name |
| `eval_invalid` | 500 | The eval's tasks, configs or graders do not load |
| `decisions_invalid` | 500 | The grader's decisions file cannot be used as written; the message names the file and the entry |
| `trial_not_found` | 404 | No saved trial at that task, config and id |
| `trial_being_graded` | 409 | A review was sent while `sift grade` is grading the trial; send it again afterwards |
| `decision_not_found` | 404 | `decisions/remove` names a decision the JSON file does not hold |
| `known_run_not_found` | 404 | The eval has no known run of that task and name |
| `known_run_changed` | 409 | The known run is not what was read; read it again before you confirm it |
| `invalid_batch_name` | 400 | The name breaks the [rules for a batch's name](design.md#batch-names) |
| `batch_not_found` | 404 | No saved trial of the eval has that batch id |
| `batch_busy` | 409 | Another process held the batch records for 10 seconds; send it again |
| `batch_unreadable` | 500 | The batch's record is not a JSON object; the message names the file |
| `proposal_not_found` | 404 | The eval has no proposal with that id |
| `proposal_conflict` | 409 | The proposal, or the file it changes, is not in the state the request took it to be; read it again |
| `proposal_unreadable` | 500 | The proposal's file cannot be read as one; the message names the file |
| `settings_changed` | 412 | See [UI settings](#ui-settings) |
| `invalid_canvas` | 400 | A `PUT` of a [canvas](#canvas) breaks its shape; the message names the field |
| `precondition_required` | 428 | A `PUT` with no `If-Match` |
| `settings_unreadable` | 500 | A `ui.json` or `canvas.sift` cannot be read or is not a JSON object; the message names the file |
| `no_home_folder` | 500 | `/api/preferences` or `/api/folders` on a machine with no home folder to keep the file under |
| `unknown_grader` | 400 | `?grader=` names a grader the eval does not define |
| `invalid_request` | 400 | A malformed name, body or field |
| `body_too_large` | 413 | A request body over 64 KB, or over 512 KB for a canvas |
| `foreign_host`, `foreign_origin`, `remote_writes_off` | 403 | See [Refused requests](#refused-requests) |
| `not_found` | 404 | No such route |
| `unsupported_method` | 501 | A method other than `GET`, `POST` and `PUT` |
| `internal_error` | 500 | Anything else |

## Refused requests

`sift serve` has no login, so it checks two request headers to keep other websites open in the same browser away from the saved trials.

- **Host.** Bound to a loopback address (the default, `127.0.0.1`), the server answers a request only when its `Host` header is `localhost` or a loopback IP. A page on a domain that its owner points at `127.0.0.1` is refused with 403, where it could otherwise read every prompt, diff and trace.
- **Origin.** A write (creating an eval, adding a folder, saving a review, saving or removing a decision, answering a proposal, or a `PUT` of UI settings or a canvas) needs an `Origin` header whose host and port equal the `Host` header, or it gets 403. A browser sends `Origin` on every POST, so the review page works unchanged, also behind a proxy on the same machine that passes `Host` through. A script must add the header itself:

```sh
curl -X POST http://127.0.0.1:7438/api/trial/<task>/<config>/<trial-id>/annotate \
  -H 'Origin: http://127.0.0.1:7438' \
  -H 'Content-Type: application/json' \
  -d '{"reviewer": "sam", "verdict": "pass", "notes": ""}'
```

With `--host` set to a non-loopback address, such as `0.0.0.0`, the `Host` check is off: anyone who can reach the port can read the trials and, as with every `GET`, the [UI settings](#ui-settings), your preferences included, and the `Origin` rule alone does not stop a page that points its own domain at that address. Such a server is therefore read-only: every write gets 403 with the code `remote_writes_off`, and the server says so when it starts. `--allow-remote-writes` turns writes back on, for anyone who can reach the port; the `Origin` rule still applies.
