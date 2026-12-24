# Changelog

All notable changes to `sift-eval` (`sift`) are documented in this file.

## [Unreleased]

### Added
- [docs/reference.md](docs/reference.md) lists every key of `eval.toml`, a task, a config and a grader, with its type, default and an example file. `overlay`, `inherit_env`, `[env]`, `needs_workspace` and `use_sandbox` were in no doc or only mentioned in passing.
- The task that `sift init` writes says when to keep `immutable_paths = ["tests/**"]` and shows a commented `overlay` line. The line fails an agent that adds tests for a feature, which 7 of 12 trials of a first real eval did.
- A trial whose output sift parsed keeps everything the agent program printed in `stdout.txt`, beside `output.txt` with the final message. The trace holds only what the parser understood, so a trial could not be read again after a parser fix.
- `sift --version` prints the installed version, and the commit when it was installed from git.
- `sift serve`: `undecided` and `undecided/grades` take `decided=1` and then list, per task, the behaviours a decision covers, with their trial counts and the decisions that cover each. A decided behaviour used to be absent from every answer, so nothing showed how many trials it appeared in or how many lines one pattern covered. See [Serving several evals](docs/cli.md#serving-several-evals).
- `sift serve`: each eval in `GET /api/evals` has `pass_rates`, the pass rate of every config with the number of graded trials behind it, and `grader`, the grader they were read with. The server keeps the figures between requests and reads the trials again when a trial or grade file changes. See [Serving several evals](docs/cli.md#serving-several-evals).
- `sift serve`: `?config_slug=` keeps the trials of exactly one config slug on `summary`, `trials` and the undecided routes. `?config=base` also keeps `base@<model>`, so the plain `base` could not be shown alone. `summary` now takes `?config=` as well.
- `sift serve`: three read-only routes for the undecided list. `undecided` returns what `sift report --undecided --json` prints, `undecided/grades` adds how the trials on each line and in each task were graded, and `undecided/evidence` returns, for one behaviour, the newest trials that show it with a sample of the tool's calls or the start of the file's diff. See [Serving several evals](docs/cli.md#serving-several-evals).
- `sift serve`: `GET /api/evals/<name>/definition` returns the eval's tasks, config names and each grader's checks in run order. `summary` and `trials` accept `since` and `until`, and each item of `trials` lists its `record_gaps`. See [Serving several evals](docs/cli.md#serving-several-evals).
- `sift report --undecided` lists, per task, each tool the agent called and each file it changed that no decision covers, with the number of trials that show it. Decisions are written by hand in `<suite>/decisions/<grader>.toml`: a behaviour or pattern is read by a named check or ignored. A trial with an incomplete record gets a line no decision can cover. See [docs/cli.md](docs/cli.md#listing-what-no-decision-covers).
- `run.json` records `batch_id`, the same for every trial one `sift run` call starts, and `experiment`, the name given with the new `sift run --experiment <name>`. With an experiment, `-n` counts only that experiment's trials. `sift report` takes `--batch` and `--experiment` to read only those trials. Trials saved earlier have neither and are counted as `untracked`.
- An agent id, a hash of the agent program, its version, the model and the saved config, worked out when a trial is read. `sift inspect`, `sift report --json` (per config: `agents`, `batches`, `experiments`) and the review server's trial list show it. See [docs/design.md](docs/design.md).
- `sift report --json` lists, per config under `checks`, how many trials each check ran on, failed, left uncertain and errored on, in total and per task. Only checks that counted toward the verdict are included.
- `sift report --agent <id>` reads only the trials with that agent id. The id changes with any config value, so the filter stops at each config edit.
- The review server's `/api/summary` accepts `?batch=`, `?experiment=` and `?agent=`, with the same meaning as the `sift report` flags. `/api/trials` accepts `?agent=` too.
- `sift serve`: the route for one trial returns `stale`, true when the grader or the task's hidden tests changed after the trial was graded. A client had to look the trial up in the summary's `stale_trials` before.
- A `trajectory` extra (`sift-eval[trajectory]`, Python 3.12 or later) that saves each Claude Code, Codex or pi trial as `trajectory.atif.jsonl`, an [ATIF 2.0](https://github.com/harbor-framework/atif) file beside `trace.jsonl`: session id, model, token counts, each step with its tool calls and results, and each Claude Code subagent as its own trajectory. No check reads it, and without the extra nothing changes. See [docs/design.md](docs/design.md).
- With a trajectory file, `agent` in `run.json` gains `session_id`, `provider`, `models`, `reasoning_effort` and `subagents`, and `sift inspect` prints a `Trajectory:` line. The agent id is unchanged by them.
- A config key `reasoning_effort`. The bundled runners pass it to Claude Code (`--effort`), Codex (`-c model_reasoning_effort=`) and pi (`--thinking`), and a custom runner reads it from `SIFT_REASONING_EFFORT`. It changes the agent id; configs without the key keep theirs. The trajectory file records it.
- A bundled runner for opencode, `snippets/runners/run-opencode.py`, with a trace parser (`trace_parser = "opencode"`, or `auto`) and a trajectory file. It passes `--auto` unless `SIFT_OPENCODE_AUTO=0`, the model as `--model` and `reasoning_effort` as `--variant`. With `SIFT_OPENCODE_AUTO=0` opencode stops at the first request it rejects and still exits 0. Written against opencode 1.18.33 and run with it against a stand-in model provider, not a real one.
- A web UI for one eval's results, in `ui/`: pass rates and costs per config, failures by task and check, single trials with their steps and diff, the eval's tasks and checks, agents, experiments, and dashboards the reader arranges. It runs from the repository with `pnpm dev` and reads a running `sift serve`; it is not in the installed package, and `sift serve` still shows its own page. See [ui/README.md](ui/README.md).
- `sift serve` saves and removes decisions for the undecided list: `GET` and `POST /api/evals/<name>/decisions`, `POST .../decisions/remove`, and `POST .../decisions/coverage`, which reports what a decision would cover without saving it. They go to a second file, `decisions/<grader>.json`, one decision on each line; sift never writes the hand-edited `decisions/<grader>.toml`, and `sift report --undecided` reads both. A saved decision covers the one behaviour it names unless it is saved with `"match": "pattern"`. See [docs/cli.md](docs/cli.md#listing-what-no-decision-covers).

### Changed
- `sift serve` bound to a non-loopback address (`--host 0.0.0.0` and the like) refuses every write with 403 and the code `remote_writes_off`, so a review can no longer be saved from another machine by default. The new `--allow-remote-writes` accepts them again. A server on the default `127.0.0.1` is unchanged. See [Requests `sift serve` refuses](docs/cli.md#requests-sift-serve-refuses).
- `sift serve` takes any number of paths, each an eval or a folder of evals, and none means the current folder. `GET /api/evals` lists the evals found, and each is served under `/api/evals/<name>/` (`summary`, `trials`, `trial/...`, `annotate`), where `trials` returns `{"trials": [...]}`. Evals are looked up on every request, so the server starts with none and picks up new ones. Started on one eval it works as before; started on a folder, the built-in page and the routes without an eval name answer 404. See [Serving several evals](docs/cli.md#serving-several-evals).
- Every error body of `sift serve` has a stable `code` beside its message, and `?grader=<name>` picks the grader for one request.
- An entry in a decisions file that names a check the grader no longer has is skipped with a warning, and listed under `stale_decisions` in `sift report --undecided --json`. It used to stop the whole file from loading.
- `rich` and `rich-argparse` are installed by default, so the styled terminal output needs no extra. For an install with no dependencies, use `uv pip install --no-deps` (or `pip install --no-deps`); sift then prints plain text. The `pretty` extra is now empty and still resolves.
- A trial whose steps were recorded has a `trace.jsonl` even when it holds no event, so a run that made no tool call differs from one that was not recorded. A Python target always gets the file. With a trace parser the file is written whenever the parser could read the agent's output.
- `run.json` sets `workspace.diff_capture_failed` when the diff could not be captured. Such a trial used to look like one that changed no file.
- The files of a repository the agent made inside the workspace (`git init`, `cargo new`) are in `diff.patch` and `changed_files` as ordinary files, and present when the trial is graded, also when the repository stands where a file of the fixture was. Such a repository used to show as one entry naming a commit, with none of its files, and one with no commit failed the whole capture. Its `.git` is not captured.
- `run.json` records what stayed out of the diff. `workspace.ignored_paths` lists files a `.gitignore` in the workspace matches that the agent made or changed; an ignored file the fixture came with is not listed while its size and time are unchanged, and neither are files under the config's `ignore_globs`. `workspace.uncaptured_paths` lists what git could not record: a path through a folder named `.GIT`, a folder nobody may open, a repository whose `.git` could not be moved. None of these fails the capture any more. Each list holds the first 20 with the full number beside it. A trial with either shows a record gap in `sift serve`, an `incomplete record` line in `sift report --undecided`, and the paths in `sift inspect`.
- A file of the fixture that its `.gitignore` matched, and that the agent stopped ignoring, is graded as the agent left it. `git apply` used to refuse the patch because the rebuilt workspace already held the fixture's copy, and the grade ended in `error`.
- An agent that deletes or breaks the `.git` in its workspace no longer loses its diff: the trial is graded on what it changed. It used to end as `agent_error`.
- A file the fixture's `.gitignore` matches is left out of the diff even when the agent force-added and committed it, because sift no longer reads the agent's index. It used to be in the diff once the agent had staged it.
- The `diff_guard` check with `anti_cheat` fails, naming the file, when a Python, JavaScript, TypeScript, Rust or Go source file is saved as binary in the patch and still exists. One NUL byte in the file, or `*.py -diff` in a `.gitattributes` the agent wrote, makes git save it that way, and a `@pytest.mark.skip` in it went unseen. `text_paths` on the check adds globs for other files. A saved trial with such a file now fails the check on `sift grade --regrade`.

### Security
- `sift run` started from a git hook, or from `git rebase --exec`, in a linked worktree inherited `GIT_DIR` and built its workspace in the user's own repository: the branch gained a `baseline` commit holding the fixture, and `user.name` became `sift`. With `inherit_env` on, the agent's own git commands went to that repository too. sift's git calls now drop every inherited `GIT_` variable, and an agent is no longer handed the ones that name a repository (the list `git rev-parse --local-env-vars` prints). sift's calls also set `core.attributesFile` to the null device, so a user's `~/.config/git/attributes` no longer changes a baseline or a diff.
- After an agent finished, sift ran `git` in its workspace under whatever the agent had left in `.git`. An external diff command, a file watcher, a `textconv` or `clean` filter, or a `post-index-change` hook set there was run by sift itself, outside any sandbox the agent ran in. So was a file watcher set in a repository inside the workspace. A symlink in place of `.git/index` had sift write a file outside the workspace, a `core.worktree` setting made the saved diff read another folder, a replace ref made it empty, and a FIFO named `.gitignore` held `sift run` open for good. sift now keeps its own copy of the workspace's repository outside the workspace and reads the diff with that, so nothing in the agent's `.git` is run or believed, and each `git` call after the agent has 10 minutes. `capture_diff` takes the provisioned workspace, no longer a path, and a workspace is removed with its `remove()`. What an agent can still keep out of the diff is in [the design notes](docs/design.md#a-workspace-is-rebuilt-from-the-baseline-never-kept).
- `sift serve` refuses requests another website's page could send. Bound to a loopback address, it answers only a request whose `Host` header is `localhost` or a loopback IP; before, a page on a domain pointed at `127.0.0.1` could read every saved prompt, diff and trace. Saving a review now needs an `Origin` header that matches `Host`; before, any open website could post a review. A script that posts reviews must add the header. See [Requests `sift serve` refuses](docs/cli.md#requests-sift-serve-refuses).

### Fixed
- docs/reference.md and the scaffolded task's comment, both new in this release, said more than the code does. A judge reads `state_fields`, not `fields`. `immutable_paths` is enforced only by a `diff_guard` check and covers only the paths its globs match. An `exec` check runs in the sandbox only with `needs_workspace = true`. A truncated diff fails the checks that need the workspace, `diff_guard` and a judge that reads the diff, not every check. An overlay must sit outside the workspace folder and needs a check that runs in the workspace. The `test_truth` example lacked `framework`.
- docs/checkers.md showed `fields` in its `decision_model` example. The check ignores that key, so a judge set up from the example never saw the diff. The key is `state_fields`.
- Codex tool calls keep their names. Most were saved as `tool_call` with an empty command, because Codex puts the name in a `tool` field that the parser did not read. A call is now saved under its tool's name, an MCP call as `mcp__<server>__<tool>` with its arguments and result, and an item type the parser has no case for under its type with every field it came with. Trials saved before this keep the old names: their raw output was not kept.
- `sift compare` exits 1 when no pair was judged, such as when the judge cannot be reached; it used to exit 0. `--help` now says that it calls a judge model, reads saved trials, and uses Ollama unless `--provider` says otherwise.
- `sift gate` without `--config` on a report with several configs gates the eval's `default_config`; when that is not one of them it exits 2 with the message on stderr. It used to print `GATE FAIL ()` and exit 1.
- `sift serve`: the `undecided`, `undecided/grades` and `undecided/evidence` routes ignored `since` and `until` and answered with every trial. They now keep the trials the `trials` route keeps, and answer 400 for a time they cannot read.
- `sift init` gave every scaffolded eval the same name, `my-coding-eval` or `my-agent-eval`, so `sift serve` on a folder holding two of them could address neither. The eval is now named after its folder, and keeps the old name only when the folder's name is not a valid eval name.
- The `diff_guard` check with `anti_cheat` skipped an added line that starts with `++ ` at the left margin, because git writes it `+++ ` like a file header. `++ pytest.skip("later", allow_module_level=True)` is valid Python and skipped a test module unseen. It also missed a pattern that follows a lone carriage return inside an added line, which Python reads as a new line. Both are scanned now.
- `sift serve` returned a trial's diff with each lone carriage return turned into a line break, so text inside one changed line could show as further lines of the patch. The diff is returned as saved.
- A `decision_model` check with `trace_summary` in `state_fields` sent the judge an empty summary when a trial had no `trace.jsonl`, and the judge's answer counted as a pass or fail. The check now returns `error` without calling the judge when the trace is missing or has an unreadable line, as the `trajectory` check does. A grader with such a check gives `error` for every trial of a runner that records no steps.
- On a terminal, the line `sift run` ends on left out `batch=<id>`, which the piped line prints and `sift report --batch` needs.
- A trial whose diff could not be captured is `agent_error` in `run.json`, but its trajectory file said `completed`. The trajectory now says `failed`.
- Writing the trajectory file takes 10 to 30% less time. The steps no longer go through a temporary file.
- An agent message containing a Unicode line separator (U+2028, U+2029 or U+0085) was dropped from `trace.jsonl`, and when it was the final answer, an earlier message was saved as `output.txt`. This affected every trace parser.
- A `trace.jsonl` with an unreadable line, such as a last line cut off when the runner was killed, no longer stops `sift grade` for the whole suite. The readable events are kept, `sift inspect` warns, and a `trajectory` check with tool rules returns `error` for that trial.

## [0.1.3] - 2026-12-24

The version is part of each grade's hash, so grades saved by 0.1.2 show as stale. Run `sift grade <suite> --regrade`.

### Added
- `sift report` compares human reviews with grades and shows the counts. `--disagreements` lists the trials where they differ, where one side is uncertain, or where reviewers gave different verdicts.
- An optional `pretty` extra (`rich`, `rich-argparse`) adds coloured output for `report`, `gate`, `inspect` and `--help`, and a progress bar for `run`, on a terminal. Piped, `--json` and `--md` output are unchanged. `run_suite` takes a new `on_progress` callback.
- `run.json` records `sift_version` and `agent` (`program`, `version`, `model`). A runner reports the first two by writing `agent.json` into `$SIFT_RUN_DIR`, which the bundled runners now do. The model the provider reports is read from the agent's output for the `claude` and `pi` trace parsers. `sift inspect` shows them.
- `sift grade --all-checks` also runs judge checks on trials a required check already failed.
- `run`, `grade`, `gate` and `inspect` take `--json`, joining `report` and `compare`. `gate --json` prints its result on stdout whether it passes or fails.

### Changed
- `test_truth` returns `fail` where it returned `error` when the test command times out or prints no summary line for the declared framework. The agent's code can cause both, and an `error` left the trial out of the pass rate. A grader with the wrong `framework` now fails every trial.
- `test_truth` scores 1 on pass and 0 on fail, like the other fixed checkers. A failed run used to score the share of its tests that passed, which an agent can raise by adding tests. The counts are still in the notes and metrics.
- `trace_parser` defaults to `auto`: sift parses the agent's output with the parser named by the `program` the runner reports in `agent.json` (`claude`, `codex` or `pi`). Trials from the bundled runners now have a `trace.jsonl` without the setting, and their `output.txt` holds the agent's final message where it used to hold the raw JSON output. Set `trace_parser = "none"` for the old behaviour. `sift report` counts runs without steps (`no_steps`) and `sift inspect` marks them.
- After a required check fails, the checks after it now run instead of being recorded as `skipped`. Their results are saved with `"counted": false` and do not change the verdict. Judge checks (`decision_model`) are still skipped there. Trials that fail early take longer to grade. Grades saved earlier keep their `skipped` entries and are not marked stale; `sift grade <suite> --regrade` fills them in.

### Fixed
- A Python target that returns a `TargetOutput` with a status other than `ok`, `agent_error` or `infra_error` is recorded as `agent_error`. It was recorded as `ok` and graded as a completed trial.
- The review page in `sift serve` marks check results that are not counted and says when a trial has no recorded steps.
- `exec` checks without a JSON verdict now follow the documented exit codes: `2` is `uncertain` and anything other than `0`, `1` or `2` is `error`. Both were graded `fail`. Run `sift grade <suite> --regrade` to update grades stored by 0.1.2 or earlier.

## [0.1.2] - 2026-12-21

### Fixed
- Resolve `tempfile.mkdtemp()` workspace paths with `.resolve()` in `provision_workspace` so `SIFT_WORKSPACE` matches `Path.cwd()` on macOS (`/var` -> `/private/var`).
- Fill `sift serve` dashboard theme CSS variables before interpolating the suite name.

### Changed
- Deduplicated shared checker, runner, decision-model, and CLI helpers (`0` `jscpd` clones in `src/sift_eval/`).
- Removed internal superpowers planning/spec files from tracked `docs/` and expanded `.gitignore`.

## [0.1.1] - 2026-12-21

### Added
- **Daytona remote cloud sandbox snippet (`snippets/sandboxes/daytona.py`):** zero-dependency cross-OS wrapper executing runners and checkers inside ephemeral Daytona Cloud sandboxes with `--network-block-all` in checker mode, safe tar.gz workspace sync (path/symlink escape checks + read-only `.git/objects/*` replacement), host-env filtering, and `--cleanup` orphan sweeping.
- **`ael` built-in checker (`type = "ael"`):** runs `ael check --no-daemon --json`, extracts structured diagnostic metrics, flags exit `3` (`spec/readonly`) as `.ael/` spec tamper, and separates setup/tool errors (`2`/`70`/non-JSON) from agent failures.

## [0.1.0] - 2026-12-21

### Added
- **Core engine** (`sift_eval`, Python 3.11+ stdlib only, zero runtime dependencies):
  - Contract-first TOML/JSONL suite loading (`eval.toml`, `tasks/`, `configs/`, `graders/`) and immutable `runs/` artifact storage with atomic writes and SHA-256 `grader_hash` staleness tracking (including `exec` script and `overlay` manifests).
  - Isolated `clean_git` workspaces with CoW copy, `@<ref>` historical checkout, agent commit & untracked-file diff capture, verified baseline tree re-materialization, and grading-only `overlay` injection.
  - Subprocess & in-process Python (`run_suite(..., target=...)`) runners with process-group timeout termination, 3-state status (`ok`/`agent_error`/`infra_error`), exit-75 transient retry exclusion, and round-robin `-n` top-up.
  - Ordered short-circuit grading pipeline with 4-state verdicts (`pass`/`fail`/`uncertain`/`error`), atomic staged `--regrade`, and `exec` checker bridge.
- **Built-in checkers:** `diff_guard` (immutable paths + added-line anti-cheat), `test_truth` (`pytest`/`vitest`/`jest`/`cargo`/`go`), `command`, `output`, `trajectory`, and `decision_model` (Vertex AI `gemini-decision-2`, Ollama `pplx-decider-flash`, generic System One).
- **Adapters:** duck-typed Pydantic AI (`from_pydantic_result`) and CLI JSONL trace parsers (`pi`, `claude`, `codex`).
- **Metrics, gating, A/B & web UI:**
  - Unweighted per-task & pooled pass rates, exact combinatorial `pass@k`/`pass^k`, CPST, p50/p95 duration, and fail-closed `sift gate`.
  - Order-swapped pairwise A/B comparison (`sift compare`) with position-bias detection.
  - Local stdlib web UI (`sift serve`) with live summary, filterable trials + Uncertain Queue, colored diffs, trace timelines, decision-model probability bars, and atomic human review sidecars (`grades/_human/<reviewer>.json`).
- **Cross-OS Python snippets:** standalone `.py` runners (`run-pi.py`, `run-claude.py`, `run-codex.py`) and sandbox wrappers (`docker.py`, `incus.py`, `nix-develop.py`), plus starter templates (`coding-agent`, `python-agent`).
