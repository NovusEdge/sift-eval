# UI discussion

Working notes for the sift UI design. This file tracks where the discussion is and what has been settled. It becomes the input to the design spec and is deleted once the spec exists.

## Order

1. **Information:** what a person needs to see, one question at a time. *(done)*
2. **Views:** which screens hold that information. *(done)*
3. **First screen:** the layout of the page a person lands on. *(in progress, drawn in Paper)*

## Status

| # | Question a person brings | Status |
|---|---|---|
| 1 | Did my agent get better or worse? | Content settled. Waiting on tracking fields and dashboard research |
| 2 | Where does it fail? | Settled |
| 3 | Why did this trial fail? | Settled |
| 4 | Can I trust the grade? | Settled |
| 5 | What is my eval not looking at? | Settled, to be expanded later. Waiting on endpoints from sift |
| 6 | What does the eval actually check? | Settled |
| 7 | What did it cost? | Settled |

The set and its order are a draft. Neither has been confirmed.

## Principles

- The reader is a person, so summaries come as charts and statistics first. Granular records are reached by drilling in, never shown by default.
- Little text. Use a symbol wherever one is enough or the meaning is obvious, such as a verdict, a direction of change or a status. A symbol still carries a text name for hover and for screen readers, and a verdict is told apart by shape as well as colour.
- Simplicity over completeness on any one screen.

## Decisions

- The UI is a set of units, one per kind of thing sift records, composed into views.
- Stack: Vite, React, Tailwind v4, shadcn on Base UI, in `ui/` at the repo root.
- transition-kit may be used directly.
- Charts are drawn with dither-kit. The user confirmed with its makers that it is open source.
- Dashboards use react-grid-layout for the grid. A custom chart is a three-field record (measure, grouping, chart type) drawn by the same dither-kit chart units the built-in overview uses.
- Paper is used for step 3 (the first screen) and for the look of each unit: designs are drawn on its canvas before any are coded. It is connected to this session. Its guide requires a design brief (mood, palette, type, direction) posted in chat before the first artboard.
- Graphic Walker is the fallback if building the chart picker ourselves proves too much. It was not the first choice because it is a free-form editor with its own renderer.
- The three layout candidates in `ui/src/layouts/` were rejected. Layout comes after information and views.

## Question 1: Did my agent get better or worse?

What sift computes today, per config: pass rate over tasks, pooled pass rate, pass@k, pass^k, counts of pass, fail, uncertain and error, agent and infra errors, cost per successful task, median duration. `sift gate` compares a report against a saved baseline report.

Not built: the pass rate as a range that keeps undecided trials.

Settled:

- This question is answered by an overview: charts and summary statistics, read at a glance. No per-trial detail here.

- Sift must record which agent ran which trials, and under which experiment, so a person can filter and group the overview. This is a change to sift's run record, and the overview depends on it.

- People can build their own dashboards, charts included, but only from a fixed set of abstract building blocks that sift supplies (a measure, a grouping, a chart type). No free-form queries. The fixed set is what keeps the scope bounded.

Overview items, confirmed: pass rate per config with change against a baseline; outcome split per config (pass, fail, uncertain, error); pass rate over time; consistency (tasks passing every repeat against tasks passing at least once); trial count behind each number.

Tracking fields, settled in sift-eval PR #28 (branch `feat/batch-and-experiment`, merging to main when CI is green):

| Field | Meaning | Old trials |
|---|---|---|
| `batch_id` | One per `sift run` call, stored in `run.json` | null |
| `experiment` | Name from `sift run --experiment <name>`, stored; one name can span several calls | null |
| `agent_id` | 12 hex characters, derived on read from agent program, version, model and the config copy | Present on every trial |

`/api/trials` items carry all three and accept `?batch=` and `?experiment=`. `sift report --json` gives per-config `agents`, `batches` and `experiments` counts, with trials lacking a batch or experiment under the key `untracked`.

Open:

- Grade history after `--regrade` is not recorded, so the overview cannot show which trials changed verdict after an eval change.
- Custom dashboards: the exact list of measures, groupings and chart types is not yet drawn up.
- Custom dashboards: the exact list of measures, groupings and chart types.

## Views

Settled. Four views and one panel, under one filter bar (experiment, batch, agent, config, task, dates) that applies to whichever view is open.

| View | Holds | From questions |
|---|---|---|
| Overview | Pass rate per config, outcome split, trend over time, consistency, cost figures, pass rate against cost. Custom dashboards live beside it | 1, 7 |
| Failures | Task-by-config grid, failures by check, always-fails against sometimes-fails | 2 |
| Eval | The checks as a chain with live numbers, and the task list | 6 |
| Undecided | The list of behaviours, deciding, and the help | 5 |
| Trial (panel) | One trial: reason first, evidence behind a click. Opened from Failures, never from navigation | 3 |

Trust (question 4) has no view; its marks appear on numbers in all of them.

## Design brief

For the Paper canvas. Posted to the user, not yet confirmed.

- Mood: instrument panel. A black face with white markings, and colour only where a lamp reports a state.
- Palette: `#0A0A0A` background, `#F2F2F2` primary text and numbers, `#8A8A8A` secondary text, `#2A2A2A` tracks and dividers, `#3DDC84` pass, `#FF5A4F` fail, `#FFB020` undecided and warnings.
- Type: Geist for labels, Geist Mono for names and figures. Sizes 12, 14, 16, 24, 64.
- Direction: dark and nearly monochrome; one large number leads; dithered charts carry the detail; green, red and amber are spent only on verdicts.

## First screen

Three Overview layouts are drawn in the Paper file "sift UI", all with made-up numbers. None chosen yet.

| Layout | Idea | Navigation |
|---|---|---|
| A · Headline | The best config's pass rate very large beside the trend chart; the other configs are rows below | Words across the top |
| B · Lanes | One full-width lane per config: name, pass rate, its own trend, cost figures, outcome split | Symbols in a left rail |
| C · Tiles | A grid of tiles (trend, one tile per config, pass rate against cost, consistency) with an empty tile to add a chart | Words across the top; the title is the dashboard picker |

The user liked B's left rail and C's tiles. Layout D combines them: the symbol rail on the left, the tile grid in the main area, the dashboard picker as the page title. The user confirmed D ("that looks nice") and added three sidebar requirements:

- The sidebar can be kept expanded (symbols with names) or collapsed to the symbol rail; a control at the bottom switches.
- The sidebar has two levels. The global level lists what sits above one eval. Inside an eval, the sidebar shows that eval's views and dashboards, with a back arrow at the top to return to the global level.
- The top of the sidebar carries the logo, not typed text: the mark alone (`docs/assets/logo-dark.svg`) when collapsed, the mark with the "sift" wordmark (the two shapes `lockup` draws in `docs/assets/make_banner.py`) when expanded.

Drawn in Paper as "Overview D · Sidebar collapsed", "Overview D · Sidebar expanded" and "Sidebar · global level". Layouts A, B and C were deleted from the file at the user's request.

Global screens, settled (the user: Agents and Experiments "prolly earn a global screen, we can cut down later"):

| Global screen | Shows |
|---|---|
| Evals | Home. Every eval with pass rate, trend and attention marks (undecided lines, stale trials). The way into one eval |
| Agents | Each agent that has run trials (program, model, config) and how it does on every eval |
| Experiments | Each named experiment and its batches: when, how many trials, result against baseline. Also the run history |
| Dashboards | Custom dashboards that mix charts from several evals; per-eval dashboards stay inside the eval |
| Settings | Runs folder, regression threshold, theme and accent, sounds |

Global without a screen: search as a command palette on a key; attention items as marks on the Evals list. Left out: accounts and teams, billing, integrations, a live "running now" screen.

The global sidebar lists these five, with search on top and Settings at the bottom.

Accent colour: the user wants one so the UI is less black and white. Three options are drawn in Paper as "Accent options": violet `#9B8CFF`, blue `#5AA9FF`, and the banner's own colours (green-tinted dark `#0E1412`, text `#EEF2EE`, verdicts `#4CC995` / `#F0705A` / `#F0C050`). The accent must not be green, red or amber, which mean pass, fail and undecided. Not chosen yet.

The user liked none of the first three. Six more were shown as an image (rendered from an HTML page, since Paper was unavailable), each on its own tinted surface: pink on plum `#FF7AC6`, ice on navy `#7FE0FF`, acid lime on olive `#D4FF3A`, cream on warm brown `#EADFC8`, periwinkle on slate `#8FA8FF`, lavender on black `#D2A8FF`. Not chosen yet.

Buttons: the user wants better buttons for actions such as adding a chart. Proposed three levels: filled in the accent for the main action on a screen, outlined for secondary actions, text-only in the accent for minor ones. Not confirmed.

Design tool: Paper's free plan ran out of MCP calls (its error said daily; its pricing page says 100 per week). Doop (doop.design, open source, unlimited MCP on the free plan, takes HTML, has screenshots and comments) replaces it for mockups. The Doop canvas is "sift UI" (`https://doop.design/c/pO7IRBRhMx`). It holds colour, type and spacing tokens, the components Button (primary, secondary, ghost), LogoMark and LogoFull, and these frames: "Overview · periwinkle on slate", "Overview · lavender on black", "Sidebar · collapsed rail", "Sidebar · global level", "Buttons". The Paper file "sift UI" stays as it is.

Accent shortlist (the user): periwinkle on slate and lavender on black. Both exist as token themes on the canvas (`periwinkle`, `lavender`); a frame switches with `data-doop-theme`. Final pick open.

Accent, settled: periwinkle on slate (`#8FA8FF` on `#0F1115`) is the default. People pick the accent in Settings; the user proposed this. Presets versus a free colour picker is my recommendation (a short preset list, each an accent plus its matching surface tint, so a pick can never land on the pass, fail or undecided colours); the user has not objected or confirmed. Lavender on black is the second preset; the rest of the list is open.

Evals home (the landing screen) is drawn in Doop as "Evals · home": the global sidebar and one tile per eval with pass rate, change, trend line, outcome split, an attention note (undecided or stale count) and a line of counts. Shown to the user, not confirmed.

Buttons, as drawn: filled accent for the main action, outlined for secondary, accent text only for minor ones. The user did not like the text-only (ghost) variant. Four replacements were drawn in Doop as "Minor button options": tinted fill, grey fill, accent outline, symbol only. The user picked symbol only ("4 maybe?", so tentative): a symbol alone in a grey square, with the action's name as hover text and screen-reader label. It is the Doop component IconButton and replaces the text "+ Add chart" in the Overview's empty tile. My addition, not confirmed: a minor action with no obvious symbol uses a grey-filled labelled button.

Canvas layout (2026-12-24): Page 1 holds screens only, eval-level screens in the top row and global screens in the second, with the two sidebar state frames below. Settled explorations ("Buttons", "Minor button options", "Overview · lavender on black") moved to an "Archive" page; nothing was deleted. The sidebars are now the components EvalSidebar (`active`: overview, failures, eval, undecided, none) and GlobalSidebar (`active`: evals, agents, experiments, dashboards, settings); new screens use them. The Overview and Evals home frames still draw their sidebar inline.

Failures is drawn as "Failures" (`kF4rzkE9Nn`), shown to the user, not confirmed. The task-by-config grid shows one mark per trial in each cell (filled red square failed, hollow amber square undecided, small grey dot passed) with passed over trials beside it, tasks sorted worst first. By check is a bar per check counting the trials it failed, with undecided as a hollow amber bar. Consistency is one bar per config: solid for tasks that always fail, hatched for tasks that sometimes fail.

The trial panel is drawn as "Failures · trial panel" (`uGa1m367Kw`), a 560px panel over the dimmed Failures screen, not confirmed. Order: task, config and repeat with previous and next arrows; verdict with duration and cost; the failing check with its note; incomplete-record warning; agent, experiment, batch; then folds for Checks, Diff, Steps and Prompt.

Step strip (the user asked for a visual of what the agent did): the Steps fold shows one bar per step, coloured and sized by kind (read, edit, command, command failed), visible without opening the fold. It should need only the `trace` field `/api/trial` already returns; whether each event carries the kind and a failure flag is asked of `finish-base-mechanisms`, unanswered. A branching graph that shows subagents is for later, since it needs the trajectory file over HTTP.

The other screens were drawn by subagents on 2026-12-24 and shown to the user, none confirmed: "Eval" (`_CPpmi2Ug0`), "Undecided" (`VtYRDVyqTJ`), "Agents" (`bsBuQRPoTc`), "Experiments" (`5t_ikVPbYH`), "Dashboards" (`YVgcItz_98`), "Settings" (`8rw4xb0PWy`). Sample data is shared across the eval screens: 8 tasks, 120 trials, 35 failed, 11 undecided. Known mismatch: Agents shows 75% for the best agent on my-coding-eval while Overview shows 73% for the careful config, because one config pools two agent versions.

Drawn inline on those frames and due to become components before the spec: outcome split bar, verdict marks, check-type icons with the required mark, tag chip, check picker popup, select, input, stepper, switch, segmented control, theme swatch, and an IconButton `check` symbol for "Checked by". Settings adds two presets whose surface colours are a subagent's picks: ice on navy and cream on brown.

Chart types (the user asked for more types, such as dot graphs): eight candidates are drawn as "Chart types · options" (`ioRx5Aepm2`). dither-kit supplies line/area, bar, radar, pie and sparkline. Dot with range, scatter, strip (one dot per trial), grid and split would be our own units. Scatter needs a second measure and grid a second grouping, so a custom chart record grows from three fields to five with two optional. Which types go in is open.

Running batches (the user, 2026-12-24: "take into account an eval that's actively running and reserve some components there"). This narrows the earlier "Left out: watching a run in progress": there is still no live screen, but existing screens reserve places, drawn as "Running state · reserved places" (`wyp3nm_SGn`), not confirmed:

- RunBar (Doop component): under the header of every eval screen while a batch runs on that eval. Name, progress, trials done of total, elapsed.
- Evals home tile and the sidebar's Evals row: a pulsing accent mark with done of total. The tile's figure stays on finished batches.
- Failures grid: the running batch gets a column; a trial mark is waiting (dashed), running (accent outline) or a verdict.
- Experiments: the running batch is the first row, with no pass rate or change until it ends.
- Running is always the accent, never a verdict colour.

Needed from sift, not asked yet: a batch's planned trial count and start time on disk when the batch starts. Today the total exists only in the `on_progress` callback inside `sift run`, and a trial in progress looks like an incomplete directory.

Fabric Kit (fabrickit.org, MIT per its GitHub repo, React 19 and Tailwind 4, installed per component through the shadcn CLI): the user wants its Progress, whose leading edge is dithered on a canvas, for the run bar. It takes a value or runs indeterminate, and has ProgressRing and ProgressSteps variants. Install: `npx shadcn@latest add https://fabrickit.org/r/progress.json`. Not installed yet.

Two more Fabric Kit components the user asked for on 2026-12-24:

- Skeleton, for every loading placeholder (decided by the user). A dithered band of dots sweeps over grey shapes on a canvas, one canvas per skeleton, drawn only while showing, still under reduced motion. Exports `Skeleton` (`shape`: line, circle, block) and `Loadable` (`loading`, `skeleton`), which wraps content and its placeholder. It installs to `components/fabricui/`, beside the stock shadcn `components/ui/skeleton.tsx` already in `ui/`, which should then be deleted so there is one skeleton. Install: `npx shadcn@latest add https://fabrickit.org/r/skeleton.json`.
- Folder (the user "really" wants to fit it in; placement not confirmed). A cloth folder, 224 by 200 by default, whose sheets fan out when it opens; each child is one sheet of short text. The cloth is a WebGL mesh, and browsers cap live WebGL contexts at roughly 16, so it suits one folder on a screen, not one per eval tile. My proposal, drawn with a stand-in as "Evals · first run" (`_WNEs6vesK`): the folder is the runs folder, shown on first run with one sheet per eval found, and again beside the runs folder path in Settings. Install: `npx shadcn@latest add https://fabrickit.org/r/folder.json`.

- Moon, "for some personality" (the user). A small moon of 1-bit dots on a 2D canvas, so many can share a page; sizes 20 (beside text) and 64. `state` is one of idle, listening, thinking, searching, speaking, done, error. My proposal, not confirmed: the moon means "an agent is working" and nothing else. It replaces the pulsing dot wherever a batch runs (RunBar, Evals tile, sidebar, the Experiments running row) with `thinking`, and sits on each Agents row as `idle` or `thinking`. `error` turns the moon red, which collides with red meaning a failed verdict; whether a broken batch may use it is open. Install: `npx shadcn@latest add https://fabrickit.org/r/moon.json`.

All four need Fabric Kit's theme CSS once: `npx shadcn@latest add https://fabrickit.org/r/theme.json`. Whether that theme clashes with our tokens is unchecked.

Expanded charts (the user, 2026-12-24): every chart tile can open in an expanded view with basic interaction, drawn as "Overview · chart expanded" (`04kq7eQeWF`), not confirmed. The expanded view is a dialog over the dimmed screen with: a time range switch (7d, 30d, 90d, all), series that hide and show on a click of their legend key, axis labels, the baseline as a dashed reference line, a crosshair with a tooltip giving each series' value and trial count at that point, and a click on a point that opens the trials behind it. dither-kit already has the tooltip, legend, axes, grid and reference line. Opening is by an expand symbol on the tile (IconButton needs an `expand` symbol) and by double-click.

Transitions (the user: "use transitions pls so it's nice"): the dialog grows out of the tile it came from and shrinks back into it, about 300ms, through transition-kit, which is already allowed. The same rule covers the other moves between states: the trial panel slides in from the right, the sidebar collapses by width, the Folder's sheets fan out. Under reduced motion every one of them switches instantly.

## Build decisions

Settled by the user on 2026-12-24, after an independent review of the build plan against the backend.

- The first screens "look good": the frames on the canvas are the starting point for the build.
- v1 covers one eval, the one `sift serve` loads. The server holds a single suite and no endpoint lists evals, so Evals home, the first-run folder, cross-eval Agents and cross-eval Dashboards wait until sift serves several.
- The baseline is the previous batch: each batch is compared with the one before it for the same config. No fixed reference and no saved report.
- The UI is developed on the Vite dev server with a proxy for `/api` to `sift serve`. Serving the built bundle from sift is a later request, and the page inlined in `serve.py` stays until then.
- Cost is a bare figure, the average cost of one trial, with a currency symbol the person picks in Settings. This replaces "$0.30 / trial".
- Work is committed to `feat/ui` and pushed to a remote branch.

My defaults, put to the user in the plan and not objected to: a number built on fewer than 3 trials gets a warning mark; currency is a symbol plus a typed rate, default 1; Moon's `error` state is unused; dark mode only; search is not in v1; custom dashboards are saved in the browser; the threshold in Settings changes the UI's marks only; the runs folder is shown, not editable.

The step strip question is answered: `trace` has `tool_call` and `tool_result` events paired by `id`, the tool `name` gives the kind, and `is_error` marks a failure. Codex traces hold commands only.

## Data sift exposes

As of main `f0411c6`, reported by the `finish-base-mechanisms` session. That session owns `src/sift_eval/serve.py` and will add endpoints on request, so this session does not edit that file.

| Need | Available | Where |
|---|---|---|
| Pass rate per config, counts, agents, batches, experiments | Yes | `sift report --json`, per config |
| Pass rate per task | Yes | `configs.<c>.tasks.<task>`: `n`, `pass_rate`, `pass@k`, `pass^k`, fail, uncertain, error, infra_error |
| Consistency across repeats | Partly | `pass^k` and `pass@k` per task. No spread measure |
| Which check failed a trial | Per trial only | `grade.json` checks, each with `verdict` and `counted` |
| Failures per check across trials | Yes (PR #29, merging) | `configs.<c>.checks.<check>`: `layer`, `ran`, `fail`, `uncertain`, `error`, and the same per task under `tasks`. Counts only checks that counted toward the verdict. Also in `/api/summary` |
| Summary and trial list filtered by batch, experiment or agent | Yes (PRs #29, #30, merged) | `/api/summary` and `/api/trials` accept `?batch=`, `?experiment=`, `?agent=`. `?agent=` matches the full 12-character id only, and the id changes with any config edit, so an agent-filtered view stops at each config change |
| Trust signals | Yes | `incomplete_dirs`, `uncertain_trials`, `stale_trials`, `counts.no_steps`, `workspace.diff_capture_failed` |
| Undecided behaviours | CLI only | `sift report --undecided --json`. No serve endpoint |
| Verdict changes after a regrade | No | A regrade overwrites `grade.json` |

Serve endpoints today: `/api/summary`, `/api/trials` (filters `?batch=`, `?experiment=`), `/api/trial/<...>`.

Planned in sift, none started: wrong-on-purpose runs, the stop rule, grade history.

Coming, pull request open in sift: an optional `trajectory.atif.jsonl` per trial (ATIF 2.0: session id, model, tokens, steps, subagents). Sift pull request 35 adds five optional keys under `agent` in `run.json`, present only when a trial has a trajectory file: `session_id` (string), `provider` (string, missing for Codex), `models` (list of every model that answered, subagents included; can be empty), `reasoning_effort` (string, missing when the config sets none), `subagents` (integer, Claude Code only). They appear in trial detail and `sift inspect --json`, not in `/api/trials` list items. A config can set `reasoning_effort`, which changes the agent id. No endpoint serves the trajectory file itself yet. The trial view and the agent filter should leave room for these.

Queued behind that, not designed: the four server needs of the undecided screen. Early notes from that session: reading the list is a thin wrapper and cheap; the write call is scoped to the one decisions file and validated by the existing loader; outcome split and evidence are separate calls keyed by behaviour, so the list keeps reading no grades; the suggested check goes to the user as a question.

## Question 2: Where does it fail?

Settled: failures are shown three ways. By task is the main picture, a grid of tasks against configs. By check (which check failed the most trials) and by consistency (always fails against sometimes fails) are smaller additions beside it.

- dither-kit has no heat grid, so the task-against-config grid is our own unit.
- By check reads `configs.<c>.checks` from the report (sift-eval PR #29).
- Grouping by task tag was offered and not discussed.

## Question 3: Why did this trial fail?

Settled. Reached only by clicking through from question 2.

- Shown first: the verdict and the one check that failed it, with its note; the agent, batch and experiment; a warning if the record is incomplete (no steps, diff not captured, timed out).
- Behind a click: the other checks, with uncounted ones dimmed; the diff; the steps the agent took, tool calls included; the task's prompt, duration and cost.

## Question 4: Can I trust the grade?

Settled. No screen of its own. A warning mark appears only when the shaky trials could change the conclusion, and it opens the list of reasons with counts.

- Shaky trials are those whose answer is not known: stale, undecided, errored, incomplete record. The spread is the pass rate if all of them failed up to the pass rate if all of them passed.
- Mark the rate when the spread is wider than 5 points. The figure matches `sift gate`'s default `max_regression` and is a default a person can change.
- Mark the comparison arrow, and leave the rate unmarked, when the spread crosses the value it is compared with.
- Mark any number built on very few trials, whatever its spread. The cut-off is not chosen yet.
- Below those lines there is no mark. The spread still shows as a faint band on the bar.
- Where a fix exists the list names it, for example regrading clears stale grades without new agent runs.

Open: whether sift or the UI computes the spread. Sift reports the counts today but no range.

## Question 5: What is my eval not looking at?

Content: one list merged across tasks, biggest first; a progress figure; trials with an incomplete record listed apart.

Two clickable variants were built for this discussion and have since been removed (the Undecided screen is not in the UI's first version). A settles a line in place with two symbols (ignore, covered by a check), and by right-clicking the line. B only reads, and offers a copy button that puts a ready entry for the decisions file on the clipboard. Neither writes to disk yet.

Settled:

- A is chosen: the UI saves decisions.
- On 2026-12-24 the user chose to make the screen a tab of Eval named "Blind spots" (considered: Behaviours, Blind spots). A sidebar entry of its own was dropped because the list is about the eval's checks, which the Eval screen shows. A behaviour is "to decide" or "decided", and "undecided" stays the verdict word.
- The screen helps the person decide, with an outcome split per line (how the trials showing the behaviour were graded), evidence on click (the commands run or lines changed), and a suggested check offered first in the menu. The person still accepts a suggestion by hand, since sift never decides a line by itself.
- The check that covers a line is picked from a searchable popup (shadcn's combobox), because a plain menu becomes hard to read once an eval has many checks. The row keeps one quiet symbol; clicking it opens a popup with a search field above the list. A search box on every row was tried and rejected as too heavy. The right-click menu on a line offers Ignore, a "Covered by" submenu with the same search field above its list, and Undo once decided.
- The action is labelled "Checked by", with the hint "a check in the eval already looks at this", because "covered by" was unclear. Every symbol's hover text says what it means, not only its name.
- The user will expand the help later. Grouping related lines was held back.

Several checks for one behaviour: works today only as separate entries, one check each. `check` as a list is refused. If any entry names a check that no longer exists, sift refuses the whole decisions file until that entry is deleted, so a second entry gives no silent fallback; the UI must surface that error and offer to remove the entry. Proper support (a list, and what a removed check does) is undecided in sift and will be put to the user by the `finish-base-mechanisms` session.

Requested from the `finish-base-mechanisms` session: the undecided list over HTTP, an endpoint that adds and removes a decision in `decisions/<grader>.toml`, the outcome split and evidence per behaviour, and a suggested check.

The data exists: `sift report --undecided` (merged, PR #27) lists per task each tool called and file changed that no decision covers, with a trial count. A person decides a line in `<suite>/decisions/<grader>.toml` as read by a named check or ignored, with patterns. `--json` gives `tasks`, `unused_decisions`, `incomplete_dirs`, `custom_ignore_globs` and `decisions_file`. Trials with an incomplete record show a reason and cannot be covered.

## Question 6: What does the eval actually check?

Settled.

- The grader's checks drawn as a chain in run order, one node per check, with a symbol for its type and a mark on required ones.
- Each node carries its live numbers from question 2, for example failed 11 of 24.
- Tasks as a short list: name, tags, whether it has hidden tests. The prompt opens on click.
- Read only. Editing the eval stays in its files.
- A behaviour marked "covered by" a check in question 5 links to that check's node.

## Question 7: What did it cost?

Settled. No screen of its own.

- On the overview, a config's tile shows cost per trial ("$0.30 / trial"). Changed on 2026-12-24: the user found "$0.41 / pass" confusing and uninformative. Cost per passed task mostly ranks configs the same way as cost per trial, and the cheap-but-failing case it exists for is already visible in the pass rate against cost chart. It stays as a dashboard measure, labelled "cost per passed task" in full. Median time on the tile was settled earlier but is not drawn.
- One chart of pass rate against cost, one dot per config.
- Per trial, duration and cost stay behind a click in the trial view.

## Open questions

- Is question 1 or question 5 the reason a person opens the UI?
- dither-kit's components have no licence set in their repository.

## Under consideration

- A custom right-click menu on things a person can act on, in place of visible buttons. Tried on variant A of the undecided list. A submenu with a long list carries a search field; this is the pattern for any long list inside a menu. Conditions if adopted: it replaces the browser's menu only on rows and units, never on plain text or empty page; every action in it has one other visible route, since nothing on screen tells a person a right-click menu exists and touch screens have no right-click.

- More chart types from dither-kit (https://www.tripwire.sh/dither-kit). The user raised it on 2026-12-24: "they got bar charts and line charts and radial and polygon ones too". The whole kit is already copied into `ui/src/components/dither-kit`, and the UI uses only its area chart (as the pass rate line), its palette and its avatar. Installed and unused: `BarChart` (plain, stacked, or stacked to 100%), `PieChart` (a donut with `innerRadius`), `RadarChart`, `Sparkline`, `DitherButton`, `DitherGradient`. The kit has no gauge, radial bar or heat grid. Its charts are drawn on a canvas, have a tooltip and a legend, and document no click callback, which matters where a bar picks a config today. Where each could go, not yet discussed:
  - Stacked bars: a chart type on Dashboards for failures by check or outcomes by config, in the same family as the pass rate line.
  - Radar: one polygon per config over the eval's tasks or checks, to show where a config is strong.
  - Donut: the outcome split of one config or one batch.
  - Sparkline: the pass rate trend beside an agent, an experiment or an eval in a list.
  Share bars inside rows and tiles use Fabric Kit's Progress since 2026-12-24, so the two kits split by job: Fabric for a bar in a row, dither-kit for a chart in a tile. Draw an options sheet before building any of these.

## Later

- Interface sounds, using https://cuelume.dev/. Not looked into yet.

### A canvas to sketch a new eval

The user's idea, 2026-12-24, in their words: "some kinda screen, like a thing to CREATE new evals but not in the literal sense, it'll be a canvas where the user can add in more blocks and connect them and add like rough text descriptions into each or smth. Then this gets passed onto an agent via a MCP so that it can work on the formal and solid stuff."

What is fixed by that:

- The screen is a canvas. A person adds blocks, connects them, and writes a rough description in each.
- The sketch is a brief, not an eval. It creates no eval files by itself.
- An agent receives the sketch through an MCP server and writes the formal eval from it.

A first reading, not yet discussed with the user:

- It is the Eval canvas in a second, editable mode. The Eval screen already draws tasks, configs, the run, the checks and the verdict as connected stages, with React Flow.
- The blocks are the same kinds as those stages: a task, a config, a check, a rule for the verdict. A block's description is free text, for example "fails if the agent edits the tests".
- The MCP server belongs to sift. Its smallest form gives an agent one read: the sketch as blocks, connections and descriptions.

Open questions, to settle before any drawing:

- What the MCP server offers beyond reading the sketch: writing eval files, running `sift init` or `sift run`, reporting back what it made.
- Where a sketch is saved: in the browser, like the canvas layout, or as a file in the eval's folder, where an agent and git can see it.
- Whether the canvas shows the agent's work coming back, for example a block turning from a sketch into a real check once its file exists.
- How a sketch starts: empty, from an existing eval, or from a template.
- Which blocks a person may add. A fixed set keeps the sketch readable for the agent. Free blocks keep it open.

When this is picked up, it follows the same order as the rest of the UI: the questions first, then the views, then mockups in Doop.

Picked up on 2026-12-26. The user's note of 2026-12-25 adds that the blocks are pre-set components (tasks, configs, checks, hidden tests, intent lines), that a person writes rough prompts into them, and that connected agents build the eval out through sift's MCP tools and proposals. On what a card is, the user said: "the card is both a step in an eval, where one could link data into it or something similar, and then define branches going into it and out of it or something, its quite open ended".

What sift can run today, against which a branch has to be read:

- Graders run checks in a fixed order. A required check that fails settles the verdict; later checks still run and are saved as not counted, and model judges after it are skipped. That is the one branch sift executes: fail goes to the verdict.
- A task picks its grader, so tasks can take different paths through checks.
- Data that goes into a step today: the task's prompt and workspace, hidden tests in an overlay, the eval's intent lines (to a judge), the trial's diff and trace.
- An agent can propose a new task only with a workspace that a task of the eval already uses, so on an eval with no tasks it cannot add one.

Settled on 2026-12-26: a branch is a sketch the agent translates, not a flow sift runs. In the user's words: "its a sketch that the agent translates kinda, but in-place with some tweaks if needed or something similar so that the rough wording/instructions and whatnot the user has passed can be turned into an actual eval like they intended". So the translation happens on the same canvas: a rough card becomes the real task or check where it stands, and the agent may reshape the sketch (merge cards, reorder, redraw a branch) where sift cannot run it as drawn. Every file still changes only through a proposal the person accepts, so an in-place change shows on the card as proposed until then. The result is an ordinary sift eval ("and then this eval can be run via sift too"): `sift run` and the UI run it like any other, and the sketch is not needed to run it.

The sketch is saved in a file of sift's own, with the extension `.sift`, in the eval's folder beside `eval.toml`. The user raised the format ("i wonder if it makes sense for us to come up with a new file format something like .sift") and wanted it. It is plain text, so git diffs it and an agent reads it: the cards, their rough text, the links between them, their positions, and for each card that became real, the file it became. `sift run` never reads it. A whole eval stays a folder, because hidden tests must be real files for the test runner and git diffs an eval file by file. A `.sift` bundle of a whole eval, for sharing, is a possible later idea and not designed.

A canvas can start three ways, chosen as in the New eval dialog ("i think a canvas can start with all 3, depending on where the user wants to take it, similar to how we do new eval creation"):

- From an eval that exists: its real tasks, configs and checks are finished cards, and rough cards go beside them.
- From a `sift init` template: the template's task and grader are cards to rewrite or delete.
- Blank, apart from what an agent needs to add a first task.

First drawings, 2026-12-26, on the Doop page "Open: sketching an eval": the shop eval with rough cards beside its real stages; the same canvas after the agent answered; the start dialog; one card through its states. They assume, and the user has not yet confirmed:

- The sketch is a third view of the Eval screen beside Table and Canvas, with a palette of cards at its left in three groups: steps (Task, Config, Check, Judge, Verdict), data a person links into a step (Workspace, Dataset, Files, Example trial), and notes (Intent line, Note). A note is never sent.
- A card has four states: rough (the person's words only), writing (an agent is on it), proposed (the agent's version waits, the person's words stay above it), in the eval (accepted). A link between real stages is solid, a sketch link dashed, a proposed link solid in the accent colour.
- One button sends every rough card as one request. The agent may reshape the sketch where sift cannot run it as drawn: in the drawing it merges a new check into the existing `guard`, and turns "only when tests fail" into a judge that runs on every trial and counts for nothing, saying why on the card.
- A proposed card links to its proposal, where it is accepted as any proposal is.

A second pass, drawn below the first as frames named "Fable · ", at the user's request. It changes:

- The agent's answer leaves every card where the person put it, with their words and title kept word for word.
- Cards are grouped by the proposal that answers them, and each group's footer carries what sift checked by machine (the do-nothing run fails, the reference patch passes, known runs hold, how many saved verdicts change) with open and accept.
- Every place the agent did something other than what was drawn is amber: the card says what changed and why, the link label says it, and the drawn branch stays as a struck dotted ghost beside the real link. A link sift cannot run turns amber before sending.
- The checks are one card in the order sift runs them, all six, so a new check or judge shows where it lands.
- Sketching is a mode of the Canvas view, not a third view, and the prompt bar sends the sketch as a chip with the person's own sentence.
- More states: reshaped, sent back, rejected, not done, words changed after acceptance; a Dataset card that becomes nine tasks and names the rows it left out and why.

Open: whether accept belongs on the canvas or only on the proposal page.

A third pass, at the user's request ("a bit more intuitive, with a tool rail as well on the side ... symbols like draw-io ... a multi-use "+" kinda button on the top instead of the "sketching" bullshit ... edit existing evals ... too text heavy rn"). The first two passes are on the Archive page. It changes:

- No sketch mode: the eval's canvas can always be edited, and the file is `canvas.sift`. A "+" at the top adds a step, data, an instruction or an intent line, starts from a template, or makes tasks from a csv or jsonl file.
- A tool rail at the left (select, pan, connect, instruction, the shapes) beside the existing zoom rail.
- A shape per kind, draw.io style: a rounded box for a task, a parallelogram for configs, hexagons for checks in a numbered lane in run order, a diamond for a branch, a cylinder for a dataset, a pill for the verdict, a sticky for an instruction. A shape holds a short name; detail is in a side panel on select.
- Instructions are stickies on the canvas, pinned to a shape or to empty space; the prompt bar sends the canvas with them.
- Revised the same day after the user's corrections: nodes are rounded cards again, never polygons ("I asked for symbols"); each card's kind is a lucide icon in its header. Cards keep the person's words and one line of facts per real stage ("i didnt mean strip out ALL fucking text"). No standing list of kinds: a "+" in the tool rail, and a right-click wheel on the canvas as the main way in (on empty canvas it adds a card there; on a card it gives that card's actions). A click on a card opens a modal with everything about it, in three states: just created, answered by the agent, and a stage already in the eval.
- After a separate review of the wheel: a single click selects a card and a double-click or Enter opens its modal (user: "single/double click make sense so we can go with that"). Each wheel has eight compass slots, five fixed in every context (N open or main action, NE ask the agent, E link, S delete or reject, W instruction), a word under each icon and no submenus. Accept opens the accept dialog. The wheel component is animate-ui's Radial Menu (user's pick over the reviewer's `@jpmarques/pie-menu`): a 291-line copy-in built on base-ui's ContextMenu and motion, both already in the UI, so it adds no dependency. To add on copy: the import path `@base-ui/react` in place of `@base-ui-components/react`, sift tokens in place of its neutral greys, a label under each icon, disabled items that keep their wedge, always eight items so the compass holds, `motion-reduce` handling, and the hub sentence. The drawings use `size` 280 and `bandWidth` 62, because an icon over a 12px word ("Instruction") does not fit the default 50px band; a slot with no action in a context is an empty placeholder item so the eight wedges stay equal. Wedges are spread evenly by item count, arrow keys follow item order (base-ui), and there is no press-drag-release. animate-ui is MIT plus the Commons Clause: use inside an application is allowed, selling or redistributing the components on their own is not.
- The agent's answer numbers each shape by the proposal that answers it, marks with an amber dot where it differs from the drawing, keeps a branch sift cannot run as a struck ghost, and lists the proposals with their proof in a side panel. The agent can ask back on an instruction.

Part 1 is built (2026-12-26). The Eval screen opens on the canvas (`/eval`), and the table is at `/eval/table`. The eval's own stages are cards with a line of trial results. A person adds rough cards (steps such as a task, config or check, data to link into a step, instructions and intent lines) with the right-click wheel, the rail's "+" or a key, links them, pins an instruction to a card as a sticky, and opens a card's dialog with a double-click or Enter. The server keeps the sketch in `canvas.sift` beside `eval.toml`, and `read_eval` returns it. Ask puts a card, a stage or the whole canvas into the prompt bar, and what is picked from the canvas is never sent as trial text. Part 2 is not built: the agent turning the sketch into the real eval through proposals that change it in place, and starting a canvas from a template or blank.

## Left out

- Reviewing single trials by hand.
- Watching a run in progress.
