# sift UI: design spec

The web UI for one sift eval. It reads the review server (`sift serve`) and writes nothing. `docs/ui-discussion.md` holds the history behind each decision; this file is what gets built.

## Scope

Version 1 covers the single eval that `sift serve` loads.

| In | Out, and why |
|---|---|
| Overview, Failures, Trial panel, Eval, Agents, Experiments, Settings, Dashboards | Evals home, first-run folder, cross-eval views: the server serves one suite and lists none |
| Expanded chart dialog, trust marks, step strip | Undecided screen: its four endpoints do not exist yet |
| Loading and empty state for every screen | Running batches: sift writes no batch record at start |
| | Search, sounds, light theme, step graph with subagents, saving human reviews |

## Stack

- Vite, React 19, Tailwind v4, shadcn on Base UI, in `ui/`. Package manager: pnpm.
- Charts: the local copy of dither-kit in `ui/src/components/dither-kit`.
- Loading placeholders: Fabric Kit's Skeleton, installed through the shadcn CLI.
- Motion: the `motion` package and transition-kit, both already available.
- No router dependency and no data-fetching dependency: a route table over `location` and plain `fetch`.
- In development the Vite server proxies `/api` to `sift serve` on port 8765.

## Look

Dark only. Values are CSS custom properties; components never hold a hex value.

| Token | Periwinkle (default) | Lavender |
|---|---|---|
| `--color-surface` | `#0F1115` | `#0A0A0A` |
| `--color-raised` | `#1A1D26` | `#1A1A1A` |
| `--color-line` | `#232733` | `#2A2A2A` |
| `--color-muted` | `#8A90A0` | `#8A8A8A` |
| `--color-text` | `#EEF0F6` | `#F2F2F2` |
| `--color-accent` | `#8FA8FF` | `#D2A8FF` |

Fixed in every preset: `--color-pass` `#3DDC84`, `--color-fail` `#FF5A4F`, `--color-undecided` `#FFB020`.

- Type: Geist for labels, Geist Mono for names and figures. Sizes 12, 14, 16, 24, 64. Radius 4px. Spacing in steps of 8.
- Green, red and amber mean pass, fail and undecided, plus the change arrows and warning marks. Nothing else uses them, and the accent is never one of them. The one exception is a diff, where added lines are green and removed lines red beside their `+` and `-`.
- A verdict differs by shape as well as colour: a filled square failed, a hollow square undecided, a small dot passed.
- Little text. A symbol stands alone where its meaning is obvious, and always carries a hover title and a screen-reader name.
- Buttons: filled accent for the one main action on a screen, outlined for others, a symbol in a grey square for minor actions.

## Words

sift's `uncertain` verdict is shown as "undecided". A "trial" is one agent attempt at one task. A "batch" is one `sift run` call. A "config" is a named agent setup.

## Shell

- A left sidebar, 232px expanded and 72px collapsed, with a control at the bottom that switches. Top: the sift logo (mark alone when collapsed). Then the eval's name, then Overview, Failures, Eval, Agents, Experiments, Dashboards, with Settings above the collapse control.
- A filter bar in the header of every screen but Settings: experiment, batch, agent, config, task, dates. It lives in the URL query, so a link carries it. The config filter means exactly one config: it is sent as `config_slug`, so `fast` does not include `fast@model`. A batch is listed by its start time (UTC) and short id.
- Dates go to the server as `since` and `until` on the summary and the trial list, so every figure follows the date filter.

## Screens

### Overview

A tile grid.

- Pass rate over time, one line per config, the lead config in the accent with a dithered fill.
- One tile per config: name, average cost of one trial, pass rate as the large figure, outcome split bar. The large figure covers every trial the filters select. A small line under it gives the last batch's own rate and its change against the previous batch ("last batch 69% ▲ 19"), so the arrow never reads as the large figure's change.
- The lead config is the one with the highest pass rate among configs with at least 3 graded trials. It is chosen from all of the eval's trials, not the filtered ones, so a config keeps its colour when a filter changes.
- The previous batch is the last earlier batch that has a graded trial of the config. It is looked up under the task filter only, so a filter on batch or dates cannot remove the batch a change compares with. The Agents screen also stays within one agent: an agent's change compares it with its own earlier batch.
- Pass rate against cost: one dot per config.
- A trial whose grading errored is in no pass rate. A config tile says how many there are ("5 grading errors") in muted text, and the Failures by-check bars say the same per check.
- Consistency: per config, the share of tasks passing every repeat and at least once.

### Failures

- By task: a grid of tasks against configs, worst task first. Each cell shows one mark per trial and passed over trials. A click on a mark opens that trial. A cell with more than 20 trials draws the newest 20 and counts the earlier ones as `+N`; a batch or date filter brings them into view.
- By check: one bar per check, counting the trials it failed, with undecided as a hollow amber bar. Only checks that counted toward the verdict are tallied, so a check that ran after a required check had already failed the trial adds nothing. A trial with two counted failures adds to two bars. The bars do not open trials in v1: no route lists the trials a check failed.
- Consistency: per config, tasks that always fail against tasks that sometimes fail. A click on a config's bar sets the config filter. The other configs stay in the tile, greyed, and a second click clears the filter.

### Trial panel

A 560px panel over the Failures screen, with its own URL. In order:

- Task, config, which repeat, previous and next.
- Verdict, duration, cost.
- The check that decided the verdict, with its note.
- When the agent itself failed (crashed, timed out, diff not captured), that is the reason shown, with the run's error and exit code, and any failed check named after it.
- A warning when the record is incomplete (no steps, diff not captured, timed out) or the grade is stale (the grader changed since).
- Agent, model, experiment, batch.
- Folds: Checks (uncounted ones dimmed), Diff, Steps, Output (the agent's output and stderr), Prompt.
- The Steps fold shows a strip without being opened: one bar per tool call, by kind (read, edit, command, failed command). Codex traces hold commands only.

### Eval

- A canvas of what a trial goes through, left to right: the tasks and configs, the agent's run, the default grader's checks in run order, and the verdict. It pans on a drag and zooms on a scroll. A stage moves on a drag; where the stages are put is kept in the browser per eval, and one button puts them back. The connections are the eval's and cannot be changed, but their lines follow the stages: a line joins the sides of two stages that face each other, and the lines from the required checks to the verdict share one run above every stage between them.
- A check shows a symbol for its type, a mark if it is required, and how many trials it failed. A required check has a second, dashed line to the verdict, because its fail settles the verdict.
- The run shows the trial count and the runs that ended in an agent or infra error. The verdict shows the graded trials by verdict, and the ungraded ones apart. Both follow the filters.
- The task list is in a drawer that opens from the tasks stage or the header: name, tags, whether it has hidden tests; the prompt opens on a click.
- Read only. The definition comes from `/api/evals/<name>/definition`, the counts from the summary and the trial list.

### Agents

Each agent that ran trials on this eval: program, version, model, config, the 12-character id, pass rate with change, trial count. A row or card opens Overview filtered to that agent.

- Two modes, list (the default) and grid. The browser remembers the choice.
- List is a table with one row per agent. Grid is one card per agent, with the pass rate as the large figure.
- One toolbar holds the search, the filters and the list or grid switch. The header has no filters on this screen. In list mode the toolbar is the top row of the table's card; in grid mode it sits above the cards.
- Search keeps the agents whose program, version, model, config name or id contains the text, ignoring case. It is not part of the URL.
- Each agent has dither-kit's avatar, drawn from its id, so the same agent always looks the same. The kit picks the hue from the id too.
- A model whose provider has a mark shows the mark in place of the provider's name, with the full text on hover; other models print in full. The trial panel does the same.
- An agent program whose maker has a mark shows that mark in place of the program's name, with the name on hover: Anthropic's for `claude`, OpenAI's for `codex`, Google's for `gemini`. Other programs print their name.

### Experiments

Each named experiment and its batches, newest first: when, trials, pass rate, change against the previous batch, outcome split. Batches with no experiment are listed as "untracked".

### Dashboards

A tile grid the person arranges. A custom chart is a measure, a grouping and a chart type, with a second measure for scatter and a second grouping for grid. Chart types: line, bar, dot with range, scatter, strip, split, grid. Dashboards are saved in the browser, separately for each eval name. A tile moves by its header or its grip; a right click on it, or a press on the grip, opens edit, move, resize and remove. A grid cell draws its newest 20 trials and counts the rest. Scatter dots at the same position are drawn as one dot with a count, and its readout lists each item.

### Settings

- Theme: accent presets, periwinkle and lavender to start.
- Regression threshold, default 5 points. It sets the UI's warning marks only.
- Currency: a symbol and a rate, default `$` and 1. sift records dollars.

## Expanded chart

Every chart tile opens in a dialog over the dimmed screen: time range (7d, 30d, 90d, all), series that hide and show from their legend key, axes, the previous batch as a dashed line where it applies, a crosshair with each series' value and trial count, and a click on a point that opens its trials. The dialog grows out of its tile and shrinks back, in about 300ms.

- Series hide and show in line charts. Scatter and consistency charts label each config directly.
- A pass rate axis always runs from 0 to 100%.
- The by-check dialog has no time range in v1: its counts come from the summary, and each range would need a summary request of its own.
- A dialog opens at "all" every time, so it starts with the figures its tile shows.

## Trust marks

A number gets a warning mark only when shaky trials could change the conclusion.

- Shaky trials are stale ones, undecided ones, and graded ones whose record gap could change the verdict (`record_gaps` on the trial list: timed out, diff truncated, diff capture failed). Each trial counts once.
- "No steps recorded" is not shaky: a runner without step recording gives every trial that gap, which would put a 0 to 100% range on every rate. A check that needs steps (a trajectory check, or a judge check given the step summary) grades such a trial as an error, which is in no pass rate. The trial panel still shows the gap.
- Ungraded and errored trials are in no pass rate, so their gaps move no range. A stale trial is the exception: it is shaky whatever its old grade was, an error included, because a new grade could be a pass or a fail.
- The range runs from the pass rate if every shaky trial failed to the pass rate if every one passed.
- Mark the rate when the range is wider than the threshold.
- Mark the change arrow instead when the range crosses the value it is compared with.
- Mark any number built on fewer than 3 trials. A change is built on two batches, so either one being that small marks it.
- When a rate and a change on one tile cover different trials (a config tile's large figure against its last-batch line), each carries its own mark, with reasons counted over its own trials.
- Below those lines there is no mark; the range still shows as a faint band on a bar.
- The mark opens the list of reasons with counts.

## Cost

A bare figure with the chosen symbol: the mean of `cost_usd` over trials that have one, times the rate. Under one unit of currency it keeps two significant digits (`$0.013`); from one unit up, two decimals. Hover text names it as the average cost of one trial.

## Motion and states

- The chart dialog grows from its tile, the trial panel slides in from the right, the sidebar collapses by width. Under reduced motion each switches instantly.
- Every screen has a loading state built from Skeleton in the shape of its content, an empty state that says what is missing, and an error state that shows the server's message.
- When a refresh fails after figures have loaded, the screen keeps them and says so in a line under its header, with the server's message.
- A screen that fails to draw shows a message in its place; the sidebar stays usable.

## Data

| Need | Source |
|---|---|
| Pass rates, counts, per-task and per-check tallies | `/api/summary`, filtered by `batch`, `experiment`, `agent` |
| Trials with verdict, cost, start time, batch, experiment, agent | `/api/trials` |
| One trial: checks, diff, trace, run record | `/api/trial/<task>/<config>/<trial>` |
| Change against the previous batch, average cost, time series | Computed in the UI from `/api/trials` |
| Check order, type and required mark; task prompt, tags, hidden tests | `/api/evals/<name>/definition` |
| Date range | `since` and `until` on the summary and the trial list |

## Served by sift, not yet used by the UI

Several evals at once (`/api/evals` and the prefixed routes), and the read-only Undecided routes (`/undecided`, `/undecided/grades`, `/undecided/evidence`). Still to come from sift: saving a decision from the browser, and a batch record at batch start.
