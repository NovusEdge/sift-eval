# sift UI: design spec

The web UI for the sift evals one server is started on. It reads the review server (`sift serve`) and writes through it the decisions made on Blind spots, the person's answers to an agent's proposals, its own settings, and a new eval. `docs/ui-discussion.md` holds the history behind each decision; this file is what gets built.

## Scope

Version 1 covers each eval `sift serve` finds, one at a time.

| In | Out, and why |
|---|---|
| Home, new eval, eval switcher, Overview, Failures, Trial, Eval with Blind spots, Threads, Agents, Experiments, Settings, Dashboards | Editing tasks or checks, starting a run, cross-eval views |
| Expanded chart dialog, trust marks, step strip, running batches | A running trial's steps |
| Loading and empty state for every screen | Decisions for single tasks: made in the hand-edited file |
| | Search, sounds, step graph with subagents, saving human reviews |

## Stack

- Vite, React 19, Tailwind v4, shadcn on Base UI, in `ui/`. Package manager: pnpm.
- Charts: the local copy of dither-kit in `ui/src/components/dither-kit`.
- Loading placeholders: Fabric Kit's Skeleton, installed through the shadcn CLI.
- Bars that show a share: Fabric Kit's Progress, installed the same way. It draws one value, so a bar with several parts is drawn as one bar per part. Bars are 6px, 8px and 12px tall, thicker than the kit's 4px, 6px and 8px. An outcome split is three 8px bars with space between them, in the order passed, undecided, failed. The range a pass rate could take lies along the passed bar, whose end is the pass rate. Each bar is a canvas, and 200 list rows of them took over a second to appear, so a list that can grow that long draws a row's canvases only while the row is on screen, and plain boxes of the same sizes and colours otherwise.
- Motion: the `motion` package and transition-kit, both already available.
- No router dependency and no data-fetching dependency: a route table over `location` and plain `fetch`.
- In development the Vite server proxies `/api` to `sift serve` on port 7438, its default.

## Look

Two modes, dark and light, and in each two presets. Dark is the default, and the system setting is not followed. The mode is `data-mode` and the preset `data-theme` on the root element; `index.html` sets both from the saved settings before the first paint. Values are CSS custom properties; components never hold a hex value.

The favicon (`ui/public/favicon.svg`, with PNG copies for other clients) is the sigma of the logo in the periwinkle dark accent on a dark surface tile, the same in every mode and preset.

| Token | Periwinkle dark (default) | Lavender dark | Periwinkle light | Lavender light |
|---|---|---|---|---|
| `--color-surface` | `#0F1115` | `#0A0A0A` | `#FFFFFF` | `#FFFFFF` |
| `--color-raised` | `#1A1D26` | `#1A1A1A` | `#F0F2F7` | `#F2F2F2` |
| `--color-line` | `#232733` | `#2A2A2A` | `#D9DDE8` | `#DEDEDE` |
| `--color-muted` | `#8A90A0` | `#8A8A8A` | `#555C6E` | `#5C5C5C` |
| `--color-text` | `#EEF0F6` | `#F2F2F2` | `#161922` | `#141414` |
| `--color-accent` | `#8FA8FF` | `#D2A8FF` | `#3F57C9` | `#7A3DBD` |

The verdict and series colours are fixed within a mode, the same in both presets. Light uses darker shades, because the dark mode's are too pale as text on a light surface.

| Token | Dark | Light |
|---|---|---|
| `--color-pass` | `#3DDC84` | `#0F7340` |
| `--color-fail` | `#FF5A4F` | `#C4261C` |
| `--color-undecided` | `#FFB020` | `#875800` |
| `--color-series-silver` | `#C9CEDC` | `#3F4759` |
| `--color-series-cyan` | `#4FB9DB` | `#0B6E8A` |
| `--color-series-pink` | `#DB7FBC` | `#A52E7C` |

- Type: Geist for labels, Geist Mono for names and figures. Sizes 12, 14, 16, 24, 64. Spacing in steps of 8.
- Corners are rounded by role, and a corner inside another is smaller than it by about the gap between them:

  | Class | Radius | Role |
  |---|---|---|
  | `rounded-xs` | 3px | A verdict mark, the ends of a bar |
  | `rounded-sm` | 4px | The focus outline around a text link |
  | `rounded-md` | 6px | A 24px button, a row that lights up in a list or menu, a one-line tooltip |
  | `rounded-lg` | 8px | A control (button, field, select, sidebar row), a box inside a card or dialog, a chart's readout |
  | `rounded-xl` | 12px | A card, a menu, a popover |
  | `rounded-2xl` | 16px | A dialog |
  | `rounded-3xl` | 24px | The prompt bar at the bottom of a screen |
  | `rounded-full` | pill | A tag, a filter, a switch between views; also dots, step numbers and the tool rail |

  Square on purpose: the marks and bars drawn pixel by pixel in a chart, the cells of a strip where each stands for one task or trial, and the tasks drawer, which touches the window's edges. A card whose rows run to its edges has `overflow-clip`, so that a lit row does not cover its corners.
- Green, red and amber mean pass, fail and undecided, plus the change arrows and warning marks. Nothing else uses them, and the accent is never one of them. The one exception is a diff, where added lines are green and removed lines red beside their `+` and `-`.
- A verdict differs by shape as well as colour: a filled square failed, a hollow square undecided, a small dot passed. The squares' corners stay at 3px, or a small one would read as a dot.
- Little text. A symbol stands alone where its meaning is obvious, and always carries a hover title and a screen-reader name.
- Buttons: filled accent for the one main action on a screen, outlined for others, a symbol in a grey square for minor actions.

## Words

sift's `uncertain` verdict is shown as "undecided". A "trial" is one agent attempt at one task. A "batch" is one `sift run` call. A "config" is a named agent setup. A "behaviour" is a tool an agent called or a file it changed. A "decision" says that a check reads a behaviour or that the behaviour is ignored. "Undecided" is a verdict, so it is said of trials only: a behaviour is "to decide" until it has a decision, and "decided" once it has one.

## Shell

- A left sidebar, 232px expanded and 72px collapsed. Top: the sift logo (mark alone when collapsed), which links to Overview. Then the eval's name beside a 28px moon (the switcher when several evals are served, see Home and switcher), then Overview, Dashboards, Failures, Eval, Agents, Experiments.
- Eval holds two rows of its own: Checks & tasks, and Blind spots with the number of behaviours to decide under the filters. The number is amber and shows only when above zero. Each row has an icon before its name: a checked list and an eye in a frame. The rows are open on Eval's own screens, where the open one has the raised fill and Eval has the text colour without a fill. On every other screen they are folded. Collapsed, hover or keyboard focus on the icon opens the two rows beside it. Threads has no row in the sidebar: the prompt bar opens it ([Writing to the agent](#writing-to-the-agent)).
- The connected agent's line, at the right end of the title's row on every screen: the agent's avatar, its name and what it does now ("reading trial patch-item · codex-low"). The avatar holds the program's logo, or a letter where sift has no logo for it, and a dot while the agent works. Next to a screen's own button only the avatar and the name show. Two agents read "2 agents" and the time of the last action. Up to three avatars show, and with more agents there are two and a count; with none connected there is no line. A click opens the agent's last actions, each linked to the trial, check or proposal it was about. Above them, on a screen of an eval, is a link to each of that eval's requests the agent has taken and not yet answered ("Has your request", then its first sentence). The names and actions come from `/api/agents`, which holds the calls made through `sift mcp`.
- While an agent works, the thing its latest call names has a frame on the page itself, on every screen that shows the thing: a solid outline, a band of dots that sweeps through it, and a flag at its top left with the agent's logo, or its first letter, and three moving dots. The flag's hover text says what the agent does. What the thing belongs to, a trial's task and config, has a quieter dashed frame with no flag. A thing as small as a column head's logo has the frame and no flag. Each agent on the eval has its own colour for its frames, from the accent and the three series colours in the order the agents connected, so two agents' frames can be told apart; no frame has a verdict's colour. The outline takes no clicks, so the thing under it works as always. A click on the flag opens that agent's last actions, as its avatar in the title row does. The frame goes when the agent has made no call for a minute, and does not move under reduced motion.
- At the bottom, in this order: "Star on GitHub", a link to the repository that opens in a new tab; the mode switch, named after the mode a click changes to; Settings; the collapse control. Each shows its icon alone when collapsed.
- The star beside the GitHub mark fills and twinkles once shortly after the page loads, and again on hover and focus. It never loops, and does not move under reduced motion. No star count is fetched: the UI calls no outside service.
- A filter bar in the header of every screen but Settings: batch, experiment, config, task, then "More", which holds the agent filter and the two dates. A filter under More that has a value is shown in the bar, so nothing set is hidden; it moves there when More closes. It has a row of its own under the screen's title, aligned with the content's left edge, and wraps on a narrow window. A screen's own controls sit at the right end of the title's row. It lives in the URL query, so a link carries it. The config filter means exactly one config: it is sent as `config_slug`, so `fast` does not include `fast@model`. A batch is listed by its start time (UTC) and short id.
- A named batch shows its name first, wherever a batch is shown or picked, with the time or short id as the quiet second part; a batch without one looks as above, and no "?" stands for a missing name. A long name is cut with an ellipsis and given in full in the title. A chart's batch axis is labelled with the name, cut to 16 characters. The picker's search matches names, and its rows show a batch that is running or stopped (see Running batches). Each batch's row in the picker, and the Batch fact on the trial screen, has a pencil that turns the name into a text field in place: Enter saves, Escape cancels, an empty field clears the name, the server's refusal shows under the field, and focus returns to the pencil.
- Dates go to the server as `since` and `until` on the summary, the trial list and the undecided routes, so every figure follows the date filter.

## Running batches

A batch that `sift run` is working on, as `batches/progress` reports it. The page asks again when `/api/events` names `batches` or `trials`, and every 15 seconds while a batch runs, because a killed run reports nothing.

- A run bar is under the header's filters on every screen of an eval, one row for each batch: a moon, the batch's name (the picker's label when it has none), a track, and figures. With no batch to show the screen has no bar. A click on the name sets the batch filter.
- The track shows the finished share in the accent and the trials in flight as a dithered edge after it, as wide as their share and never under 32px, so that it fades out. Nothing is printed on it. It is a progress bar to a screen reader, and hover or keyboard focus opens the counts (finished, in flight, waiting, jobs) and up to six of the trials in flight, each with its task, config and how long it has run, then "+N more".
- A running bar has a working moon, "18 / 40", the elapsed time and, once as many trials have finished as the run has jobs, and at least 3, "about 4m left": the elapsed time per finished trial times the trials still to finish.
- A batch that stopped, and was last heard from less than 24 hours ago, has a still moon, a grey track with no edge, "stopped at 31 of 48", the time it was last heard from and a dismiss button. Dismissed batches stay dismissed in that browser.
- A bar the page saw running reads "finished · 40 of 40 · 12m 3s" for 8 seconds after its batch ends, then goes. A batch that had ended when the page loaded has no bar.
- At most three running batches have a bar, newest first, then "2 more running". At most three stopped ones have one.
- With more than one bar, only the lead shows: the newest running batch, or the newest batch when none runs. A button at its end gives the number of the others ("+2"), says what they are in its hover text ("Also: 2 stopped"), and opens them under the lead. The browser keeps whether they are open.
- In a narrow window the time left goes first, then the elapsed time. A long name is cut with an ellipsis and given in full in the title. The bar never scrolls sideways.
- While a batch of the open eval runs, its moon in the sidebar works and the tab's title starts with the count, "(18/40) Overview · sift". An eval's card on the home shows a working moon and the count in place of its line about failing tasks. With several batches running, the count is the sum of them.
- The figures of every screen are read again as trials are saved and graded. A screen keeps what it shows until the new answer is there, with its focus, scroll position, page and open dialog.
- A screen reader hears no announcement as the counts change.
- Where a batch is working, a running trial is a small square filled with the accent and one still to start a hollow square with a dashed outline in the muted colour. Nothing is drawn on them, and verdict colours stay for finished trials.
- By task marks a cell that a running batch has not finished: the running mark when at least one of its trials is in flight, else the waiting mark. The mark is under the figure, or alone in a cell with no result. The hover text and name add the counts ("1 of 1 passed, 1 running", "2 waiting"). A cell with no result opens nothing and is no button, but the arrow keys stop on it, and focus stays with the cell when its first result arrives. A config or task with no trial yet has its column or row, such a column after the others. A legend for the two marks is under the table while the page of configs shown has one.
  - Per task and config, running is the trials in flight and waiting is the planned trials less those and less the batch's finished ones. Marks follow the batch, config and task filters. With an experiment, agent or date filter there are none, because a trial that has not run cannot be matched to it.
  - The running mark pulses, and is still under reduced motion.
- In the batch picker a running batch has a working moon before its label and "37 / 198" after it, and a stopped one "stopped at 16 of 56".
- On Experiments a running batch's row has "37/198" under trials and a working moon in place of its pass rate. Its pass rate and change stay empty, and say "still running: 37 of 198 trials" on hover: part of a batch compares badly with a whole one.
- The picker and Experiments list a batch once it has a finished trial under the filters.
- A running batch's figures are partial, so it is never the batch a screen picks as the newest and never compared with another. A stopped batch gets no more trials and counts as finished, as does a batch that recorded no progress.
  - "Newest batch" is the newest batch that is not running, and the picker and the pass rate dialog then call it "Newest finished batch". When every batch is running, the newest one is used.
  - No change is shown for a running batch, and a later batch takes its change against the newest earlier batch that is not running. This holds for Overview's "last batch", the config dialog and tiles, Agents and Experiments.
  - A chart over batches, the home card's sparkline among them, leaves a running batch out. A config with no finished batch keeps its point there.
  - While a batch runs, the home card's lead and its pass rate are worked out without that batch's trials, unless the eval has no other batch.

## Addresses

An eval's name is always in the address: `/e/<name>/<screen>`, with Overview at `/e/<name>`. `/` is the home when several evals are served or a new one can be created, and goes to the eval when one is served and none can be. An address without the prefix, such as `/failures?config=a`, goes to the same screen of the one eval served, filters kept, and to the home when several are. A name the server does not have shows "No eval named x" and a link to the home. Going to another eval or to the home drops the filters.

## Home and switcher

The home has a card for each eval, the last run first: a moon, the name, the time of its last run, and the folder the eval belongs to; the lead config (chosen as Overview chooses it) with its model, its pass rate in large type, a warning mark when its grades are stale, and a sparkline of its pass rate in each batch on a scale of 0 to 100%; the counts of configs, tasks and trials; and how many tasks fail every time, else the task with the highest share of failed trials. A card whose eval has waiting proposals says how many, as a link to them. The rest of the card is one link to the eval's Overview. An eval that could not be loaded shows its error and is no link. One with no trials says "Next: write tasks" and gives the guide file for an agent: the end of its path, with the whole path on hover and in the copy. The sidebar there has no screens and no Settings.

The switcher is the eval's name in the sidebar, with its folder under it; collapsed, the moon alone. It opens a list of the evals with a search field: a mark, the name, the folder, the last run and the lead's pass rate, the current eval ticked, and last "All evals". The arrow keys move, Enter goes, Escape closes and the focus returns to the name. A switch keeps the screen, except that a trial goes to Failures and a proposal to the list of proposals. With one eval served and none to create, the name is plain text.

## New eval

The server can create an eval in a served path that is a folder of evals. The home has a "New eval" button in its header when such a folder is offered or one can be added (`can_add_folders`), and with no evals the same button is the main action, over the first folder's path. A server started on a single eval opens that eval, so it has no home and no button.

The button opens a dialog: name, template ("Coding agent", "Python agent", one line each), agent (coding agent only), and the folder's path with the name on it, a select when several folders are offered.

Where a folder can be added, an open-folder icon button beside the path, named "Another folder" in its hover text, turns the field into a path input, whose placeholder has the shape of the server's paths, with Add and Cancel. Enter adds, Escape returns to the list without closing the dialog, and the server's refusal shows under the input. The added folder is selected. With no folder offered the form opens on the input, with no Cancel. Create is off while the input shows. A folder with no eval in it shows nothing on the home.

The name is checked while typed against the server's rules, and against the names of the evals listed; the server's refusal is shown under the field, and any other failure under the form with its reason. The dialog stays open while it creates. On success the UI opens the new eval's Overview.

Beside the form, under 900px below it, is Fabric Kit's Folder, open: one paper for each file the current choices write, and the name on its front. The list is `ui/src/lib/data/initFiles.json`, which a Python test compares with what is written. The vendored component differs from the published one where its comments say so.

## Screens

### Overview

An eval with no trials shows three steps and no filters: "Write tasks" with the task count and the guide file (no tick, since a starter task cannot be told from a written one), "Run" with its command, and "Read results" with `sift report`. Each command or path has a copy button.

With trials, the screen opens on the newest finished batch (see Running batches). Under the filters is one sentence about what is shown, and at its right a switch of two icons, named "Charts" and "Table" in their hover text, kept for each eval (see Settings). Charts is the four cards below, Table the table of configs.

- The batch picker leads the filter bar. With no `batch` in the address it reads "Newest batch · <time> · <short id>" and the screen shows the newest batch among the trials the other filters let through. A newer batch that is running is passed over, and the button then reads "Newest finished batch · <time> · <short id>". It offers that entry, "All batches" (`batch=all` in the address, which no other screen filters by) and every batch. A link out of the screen from a chart, a radar or a config's dialog carries the batch looked at. Trials of no batch are shown when no trial has one, and with "All batches". Other screens have no default batch.
- The sentence: "Batch 6f148c ran 6 configs on 11 tasks: 88 trials, 38 passed, 50 failed." With several batches it starts "4 batches ran", and undecided trials, grading errors and trials without a grade are added when there are any. A running batch shown alone reads "Batch cb3a61 is running: 64 of 198 trials so far, 2 configs on 11 tasks, 38 passed, 26 failed."
- The cards start as: pass rate (two thirds of the width) and pass rate against cost; under them tasks by config (two thirds) and the share of failed trials by check. A pointer drags a card by its header and resizes it from its corner, down to a smallest size at which its chart can be read. The arrangement is kept for each eval, and "Reset layout" beside the switch shows when it is not the default. There are no keys for moving or resizing: the keyboard has the default tab order whatever the places are, and can press "Reset layout". In a window too narrow for the grid the cards are stacked.
- Every graph's axes have titles. Every chart but the scatter is drawn by dither-kit with its gradient fill: the pass rate chart, the radars and the bars. A line or polygon is dotted only where it has to be told apart from another in the same chart.
- Pass rate: one line per config, with a switch "by latest", "by difficulty", "by batch". It opens on the first. The bottom axis is titled "trials so far", "tasks, easiest first" or "batch". Six lines or fewer are all named at their ends; of more, the top five are named and the rest are faint, and the hover readout names them. Configs that end at the same figure share a label. Each line has its config's colour and shape, as elsewhere in the UI, the lead's in the accent. Under the lead's line is its fill: the range below as trials come in, and the area down to the axis in the other two forms. The arrow keys move a crosshair over the graph.
  - By latest: a config's graded trials in start order, point n being its pass rate over the first n, so the last point is its pass rate. The lead has a shaded 95% Wilson interval on passed over graded at each n, with one line under the graph saying so.
  - By difficulty: tasks ordered by the share of their trials passed over every config under the filters, easiest first, ties by name. A config's point at a task is the mean of its per-task pass rates over the tasks up to there that it ran. A click on a point opens that task's trials.
  - By batch: the pass rate in each batch, drawn over every batch under the other filters, whichever one the screen shows. A click on a point opens that config's trials of the batch.
- Pass rate against cost has three forms, with a switch under its header: "scatter" (the default), "per pass" (cost of a pass) and "bars" (rate and cost). All three draw the picked configs in the card's time range.
  - scatter: one dot per config, the y axis "pass rate" and the x axis "cost per trial". With no recorded cost for any config, it says so in one sentence.
  - cost of a pass: a bar per config for its average cost per trial divided by its pass rate, cheapest first and ties by name, with the pass rate beside the name. A config that passed nothing is listed under the bars as "no pass" with its average cost.
  - rate and cost: a row per config, highest pass rate first and ties by name: its mark and name, a pass rate bar, and a cost bar on a scale that ends at the dearest config. A narrow card puts the name on a line of its own.
  - In both bar forms, configs with a pass rate and no recorded cost are listed apart under "no recorded cost" (beside the bars where there is room), and configs with nothing graded under "nothing graded". A row opens the config's dialog. The rows scroll inside the card.
- Tasks by config: a grid of radars of one size, at least 180px across, a spoke per task. First, with more than one config, a radar over all of them, showing the share of the configs that ran a task and passed every repeat of it. Then one per config, showing its share of passed trials, with its name and its pass rate in larger type. Task names stand on the spokes where the radar is large enough, and otherwise show for the spoke pointed at; the arrow keys move between spokes. A dashed ring marks a task the config did not run. A config's name or radar opens its dialog, and a spoke of the radar over all configs opens that task's trials. More than eight configs open with "Show all". "N findings" in the header counts the findings under the filters and opens Failures. With fewer than 3 graded tasks there are no radars.
  - Under each config's radar, two lines that open Failures for that config. The first says what it fails, where a task is failed when none of its graded trials of it passed: the names of one or two tasks ("fails get-item, patch-item"), else a count ("fails 8 of 11 tasks"), or "passes every task". The second names the checks that failed trials, most first ("on docs only", "on tests and docs", "on docs, tests, lint", and "and 2 more" past three), and is left out when the server gives no per-check counts or no check failed one.
- Share of failed trials, by check: a bar for each check with its share, or "none".
- The pass rate and cost cards have a kept view for each eval. The pass rate card's holds the form and the picked configs, the cost card's the form, the picked configs and the time range. The page filters are not part of it. "Keep this view" in the expanded card shows when the dialog differs from what the card draws; after it, the card draws that view and the dialog opens on it, also on later visits. "Reset to default", shown when something is kept, puts card and dialog back to every config, and to the first form or to all dates. A screen reader hears which of the two happened. A card that does not show the default has a bookmark icon in its header, whose name and hover text say what is kept. A kept config that the filters leave out is skipped; when they leave out every kept config, the card draws every config and the mark says so.
- The expanded pass rate card has the same switch, a larger graph and the config picker, and says which batch and how many configs are drawn.
- The table has one row per config among the trials shown, for any number of configs. Its columns:
  - config: the agent program's mark (else its model maker's mark, else a terminal symbol) and the name, with "+1" and so on when more agents ran it
  - agent, model: program and model in muted text, on two lines when the table is narrow
  - pass rate: the figure and a bar of that length, the lead's in the accent and the others in the text colour. Where the rate could differ, the range lies over the bar: amber when the rate is shaky, faint otherwise
  - could be: for a shaky rate, the warning mark and the range ("33 to 62"); with too few trials, the mark with "only 1 trial" and no bar
  - last batch: its rate and the change against the batch before, each with its own warning mark, "new" without an earlier batch, a dash named "its batch is still running" when the config's graded trials shown are all in running batches, or "?" when no graded trial has a batch
  - passed · failed: a two-colour bar and both counts, then the undecided in amber, and timeouts, agent errors, infra errors, grading errors and trials without a grade in muted text, each only above zero
  - cost: the average of one trial, or "not recorded"
  - trials
  - tasks: a cell for each task with a graded run that passed or failed, or with repeats that differ, in the three treatments of Consistency, failing first. A task with one run is drawn by that run's result, passed as passes every time and failed as fails every time; mixed needs repeats. The key of the three is behind the question mark in the column's header, and the hover text has the task and its state, or "passed its one run". Above 24 such tasks the strip is three segments as long as the states' shares. A config with no task that has a verdict reads "?". The column sorts by the share drawn as passing, then the share that is mixed.
- The best pass rate is first; equal rows go by most trials, then by name. The headers of pass rate, last batch, passed · failed, cost, trials and tasks sort by their column, and a second click reverses it. A missing value is last in both directions. Configs with no graded trial are a second group at the bottom under "No pass rate: nothing from these was graded", each saying why ("never ran: 9 infra errors").
- The table is in pages of 10 configs, with a choice of 25 or 50 that is kept, and the pager of Blind spots as its last row. The position counts configs ("1 to 10 of 24 configs"). The sort applies to all configs, and the group without a pass rate comes last, its heading on every page that shows one of its rows. The page number is not stored: a change of sort or filters returns to page 1. It is not drawn for 10 configs or fewer.
- The table does not scroll sideways in a window of 1000px or wider with the sidebar expanded. All nine columns show where the table is 880px wide or wider, which a 1280px window gives. A narrower table puts the agent and model under the config's name and leaves out the trials and tasks columns, which the config's dialog has. Below 1000px the table scrolls sideways in its own box, and the config column stays in view.
- The lead config is the one with the highest pass rate among configs with at least 3 graded trials. It is chosen from all of the eval's trials, not the filtered ones, so a config keeps its colour when a filter changes.
- The previous batch is the last earlier batch, not running, that has a graded trial of the config. It is looked up under the task filter only, so a filter on batch or dates cannot remove the batch a change compares with. The Agents screen also stays within one agent: an agent's change compares it with its own earlier batch.
- A click on a row, or on the config's name, opens a dialog that grows from the row. A click on a control inside the row, such as a warning mark, does that control's job only. Closing returns focus to the name. The dialog is titled with the config's name and shows, under the current filters:
  - the pass rate, and for a shaky one its range and the reasons in words
  - the outcomes: the passed and failed counts in words, then the undecided, grading errors and trials without a grade where there are any, over one bar split into passed, undecided and failed
  - the last batch as a sentence ("38%, down 13 from 51%", "100%, the same as the batch before" or "First graded batch: 100%"), with its warning marks, and the time and batch id of it and of the one before. The change in points, here and wherever a change is shown, is the difference of the two printed percentages
  - average and total cost, trials and batches
  - pass rate by batch, as a line with a time range, the previous batch as a dashed line, and a click on a point that opens its trials
  - the radar by task for this config alone, over every task under the filters, with a ring on those it did not run; with fewer than 3 tasks under the filters, a sentence says a radar needs that many. A click on a spoke opens Failures for that task and config
  - "Trials per task", one line per task with the lowest share of its trials passed first, then by name: the task, one bar split into passed and failed trials (undecided, errored and ungraded trials leave the track empty), and "N of M passed". A line opens Failures under that task and config. The section has no key line and draws no mark per trial
  - each agent that ran the config: program, version, model and trial count
  - links to Failures, Experiments and Agents that set the config filter and keep the others

  The dialog is as high as its content, up to 88% of the window, and its body scrolls past that. A config tile on a dashboard opens the same dialog from its expand button.
- A trial whose grading errored is in no pass rate. A config's row or dashboard tile says how many there are ("5 grading errors") in muted text, and the Failures by-check bars say the same per check.

### Failures

The screen scrolls as one column: Findings, then By task, then By check and Consistency side by side.

- Findings: statements about the trials under the filters, one row each. A row has the statement, a line of detail, one bar over the trials of the cells it is about (a cell is one task under one config) split into passed, undecided and failed with the count beside it ("19 of 40 passed"), a tag naming the check behind it, and "Open N trials" for its trials that did not pass. When none of its trials has a verdict the bar is a dashed empty track and the count reads "9 no verdict". The detail leaves out a count the bar already says. The header counts all the trials and each verdict among them. When every trial under the filters passed, the tile shows "100%" in the pass colour with "all N trials passed" in place of a sentence.
  - No verdict: a config with at least 2 trials and none graded ("never got a verdict"), then, leaving those configs out, a task with at least 2 trials and none graded. Graded means passed, failed or undecided. When every one of the trials ended in an agent or infra error, the detail and the tag say which.
  - Task: a task with at least 3 graded trials that no trial passed ("never passes"), or that at least half of 2 or more configs with graded trials of it never passed, with at least 3 graded trials among those configs ("N of M configs never pass it"). The trials of a config that never got a verdict are left out.
  - Config: a config with at least 3 graded trials and no pass, while another config passed something ("never passes").
  - Cell: a config with at least 3 graded trials of a task and no pass, when it passed some other task and the task has no finding of its own. The row reads "fails every time" when every graded trial is a fail, and "never passes" when some are undecided. The configs of one task share one row.
  - Check: a check with at least 2 failed trials, all under one config while the check ran on 2 or more configs ("fails only under"), or else all on one task while it ran on 2 or more tasks ("fails only on"). The detail's "N of M failed trials" is left out when the server does not count a check's failed trials, or N would exceed M. A check's row over the same cells as a task, config or cell row is dropped.
  - Tag: the check that failed the most trials of the row's cells, or for a row with no verdict the check that could not grade the most.
  - Order: most trials not passed first, then no verdict, task and config, check and cell findings, then by name. The first 6 show, with "Show N more".
  - Under the list, a line counts the passes of the tasks that no row names. With failures and no finding it reads "No finding for the N failed trials; the table below shows where they are.". With no finding, no failed trial and some not passed it reads "Nothing failed. N trials did not pass or fail.", and when every trial passed the 100% above takes its place.
  - The marks are grouped by config, in run order, up to the newest 20 of a config, with the earlier ones counted as `+N`. A mark opens its trial. Each strip is one tab stop: Left, Right, Home and End move inside it. Hovering a mark, or moving keyboard focus to it, shows a card with the trial's verdict, run status, task, config, repeat, start, batch, duration, cost, agent and record gaps, then its checks, failed and undecided first. The checks are fetched once per trial, only after the card has been open for a moment; there is no card on touch.
  - "Open N trials" opens the first of them, and the trial screen's previous and next then go through those trials only. The address names the finding (`finding=`), and previous and next are off until the finding's trials are known.
- By task: a table of tasks against configs, worst task first. A cell reads passed over graded trials, or "?" when none of its trials was graded, with the number of them in its name and hover text. A click opens its first trial that did not pass, or its first trial when all passed. No task name is dimmed. A running batch adds its marks (see Running batches).
  - Columns are ordered by failed trials, most first, then by other trials that did not pass, then by name, so configs without a verdict come before those that passed everything.
  - A column's head is a name slanted, the mark of its newest trial's agent or model under it, and its count of failed trials under that. The name is the model's, as the last part of how it is written ("Kimi-K3.1-Pro"). It is the config's own name where the model is not recorded, where another config on the table has the same model, or where the model is written like another config's name, so no two heads name the same thing. A name longer than 14 characters is cut at its end with an ellipsis; names that would then read the same are cut in the middle instead. A tooltip on hover and on keyboard focus has the full config name, the model, the agent program where recorded and the failed count. The head's accessible name is the full config name.
  - The table never scrolls sideways. It shows as many configs as fit its width, and the rest on further pages under the same task column, with "1 to 11 of 24 configs", Previous and Next. A filter that leaves fewer pages goes to the last one. The page is not in the address; it is kept in the history entry, so that Back from a trial returns to it.
  - The heads are one tab stop and the cells another. In both, the arrow keys, Home and End move, and turn the page when they reach a config on another one.
- By check: a ranked list, one line per check, the most failed first, with a rule between lines. The name is at the left, then the count of trials it failed and its share of the failed trials under the filters. Both figures count the trials the check failed that were graded as failed (`failed_trials` in the summary). A trial it failed that an error in grading left without a verdict is named in the line's hover text and is in neither figure. A trial counts under each check it failed, so the shares can add up to more than 100%. A check with no failed trial shows a dash for its share. Undecided trials follow the count in amber ("2 + 11"). The lines start at the top of the tile. The tile prints no footnote; the Dashboards "By check" chart keeps its one. Only checks that counted toward the verdict are tallied, so a check that ran after a required check had already failed the trial adds nothing. The lines do not open trials in v1: no route lists the trials a check failed.
- Consistency: how the repeats of each task agree, one bar for each config, worst first: by the share of its tasks that fail every time, then the share that is mixed, then by name. A task with two or more graded runs is in one of three states: fails every time (solid fail colour), mixed (hatched amber: the graded runs differ, so a pass beside an undecided run is mixed) or passes every time (a quiet fill in the line colour). A task with one graded run, or with every run undecided or none graded, is in no state and has no piece. The bar is cut into one piece for each task, the states side by side, and nothing is printed on a piece. Beside it the counts stand under Fails, Mixed and Passes, left out under 460px; a config with no task in any state has no bar and reads "?" in those columns, or in the bar's place where they are left out. Below is the legend of the three. Where a piece would be under 8px wide, every bar of the chart is three segments instead. A piece's tooltip, on hover and keyboard focus, has the task, the config and "1 of 3 passed"; a segment's names its tasks, up to 8. A click on a piece opens the first trial of that task and config that did not pass, or the first when all passed; a segment of several tasks opens the expanded view from a tile, and there the config on Failures. The pieces are one tab stop: Left, Right, Home and End move along a bar, Up and Down between bars. A click on a config's name sets the config filter; the other rows stay, greyed, and a second click clears it. The tile lists 11 configs and counts the rest ("13 more"), which opens the expanded view: every config, scrolling down.

### Trial

A screen for one trial at `/e/<name>/trial/<task>/<config>/<trial id>`. Two columns that scroll on their own: a rail with what was decided, and a column with what happened. Under 1100px the rail is above the column.

The header has the task, the config, the walk and the way back:

- Previous, the counter and next all go through one set of trials: a finding's trials when the screen was opened by its "Open N trials", and otherwise the repeats of the trial's task and config that the filters let through. Previous is off on the first and next on the last. The counter is the trial's place in the set ("2 / 19"), and is left out until the set is known.
- The counter is a button, with an up-down mark, that opens the set: a row for each trial with its verdict mark, task, config with the maker's mark (and the repeat number where the set has several trials of that task and config), the reason it did not pass, time and cost. The current trial is marked. A set of one has no button: the counter is plain text. The list stays inside the content area, clear of the sidebar. A set of more than 10 has a search field that filters by task, config or reason; typing shows it in a shorter one. The arrow keys move, Enter opens the trial, Escape closes and the focus returns to the button. The first 200 rows are drawn, and the current trial in its place when it is past them; the list then ends "first 200 · search to narrow"; a search looks through the whole set.
- The reason is the server's: the name of the deciding check, or "timed out", "diff not captured", "agent crashed", "run failed" or "grader failed", as the reason box in the rail has it. It is empty for a pass and "?" when the record says nothing.
- A step or a pick replaces the history entry, so one Back leaves the trials, and a reload keeps the trial and the set.
- The way back is named after the screen the trial was opened from, and is Failures when none is known. It and the browser's Back return that screen with its filters, its scroll position and its focused control. A dialog that was open there, and what had been expanded or picked on the screen, is not restored.
- The heading takes the focus when the screen opens.

The rail, in order:

- The verdict, and under its word how well founded it is, from the graded verdict: "checked · from record", "judged · by check", "unobserved · accepted", or "cannot tell · from record". Each grade says what it means on hover. Where the graded verdict differs from the verdict shown, the line says so ("record fail · judged"). A trial with no graded verdict has no line.
- The check that decided it, with its note. When the agent itself failed (crashed, timed out, diff not captured), that is the reason shown, with the run's error and exit code, and any failed check named after it. A passed trial has no reason box.
- A warning for each gap of the record (no steps, diff not captured or truncated, timed out), for a stale grade (the grader changed since), and for each warning the run recorded.
- The checks, each with its result and note. An uncounted one is dimmed and says "not counted". One whose own answer is checked is marked "checked"; a judged answer has no mark. A line opens on the outcome, its kind (wanted, forbidden or watched), the answer, the proof, the score and the check's metrics. A line the grade holds none of these for does not open.
- Time; cost, with whether the agent program or the config's prices gave it, over the input, output and cached tokens; agent program with its version, settings (user or isolated) and agent id; model; what the agent had loaded, where the program reports it, as counts of plugins, MCP servers, skills and hooks run that open the names (8 of a list, the rest behind "N more"); experiment; and the batch's start and id.

The column has four sections:

- Steps: a table of turn, tool, target and status, a line per tool call, with what the model said between the turns, cut at two lines. A call the agent's own checks failed it for is in the fail colour with the check's name. A file change shows its lines added and removed. A row opens in place when it has output or a diff, or when its line does not show its target whole: the whole command or path, the diff of each file at the last step that changed it, and the output's first three lines with the rest behind "N more lines". The arrow keys move between rows and Enter opens and closes one. A command that exited non-zero shows `exit N` for its status, in the fail colour when the agent program also called the call failed and muted when it did not. A Time column says how long each call ran; it is drawn only when the trace records that for some step, which pi and opencode traces do. An open row says when the call was made, from the trial's first event, with the date and time on hover. A field the trace lacks is left blank.
- Diff: a part per file, closed past 2,000 lines in all.
- Output: the agent's output and its stderr.
- Prompt.

A long text is drawn up to 500 lines or 50,000 characters and says how much is left out. A path inside the trial's workspace is shown relative to it. For a trial saved before sift recorded the workspace's path, the workspace is the folder in which the calls changed the most files of the diff, and paths are left as they are when that does not settle it. Codex's empty `exec` calls, which wrap the calls beside them, are not steps.

An id with no trial says "Trial not found" with the way back.

### Eval

Three screens. Two are rows under Eval in the sidebar and titled with that row's name: Checks & tasks at `/eval` and Blind spots at `/eval/blind-spots`. The third, Threads at `/eval/proposals`, opens from the prompt bar.

Checks & tasks:

- One line names the default grader and counts its checks ("Grader default · 6 checks in order"), then lists the other graders if the eval has any. Nothing on it can be picked.
- Two columns: Checks, 400px, then Tasks. Where the content is narrower than 896px (a window of about 1200px with the sidebar open) they stack, checks first. The screen scrolls as one; neither column scrolls on its own.
- Checks is an ordered list joined by a line. Each has its number, its name, a `required` tag (hover: a fail settles the verdict), what it runs and what it looks at ("runs hidden tests · looks at the result"), and at the right the failed trials out of the trials it ran on ("54 of 431"), with the fail mark when any failed. Undecided trials and grading errors are counted under that figure when there are any. A check that no trial has a result from says "no results", and "?" stands where the counts are not known.
- Checks that observe one declared outcome are bracketed at the left, with the outcome's name and kind (wanted, forbidden or watched) once above them. They keep their own numbers and counts, and the list stays in run order, so checks of one outcome that do not follow each other get a bracket each. A check that observes an outcome alone shows nothing extra.
- Tasks is a table: task, tags, pass rate (a bar, the percentage and "19 of 40", passed out of graded trials), and a chevron that opens the prompt under the row. A click on the row does the same. The open prompt can be picked for the prompt bar as "Prompt of <task>", whatever its length: it goes to the agent with the task's name and the prompt's text. A rate that shaky trials could change carries the trust mark (see Trust marks). The worst pass rate comes first, and a task with no graded trial comes last with "?". The table is in pages of 25, with a choice of 10 or 50 that is kept, drawn as on Blind spots.
- The heading counts the tasks and says how many have hidden tests. When only some do, a lock marks each of those.
- The filters change every count and rate. All checks and all tasks stay listed.
- "Open in canvas", at the right of the title's row, leads to `/eval/canvas`, which shows the same checks on a canvas. "Back to table" leads back. It is kept until an eval can be sketched on the canvas.
- Read only. The definition comes from `/api/evals/<name>/definition`, the counts from the summary and the trial list.

Canvas (`/eval/canvas`, where the sidebar marks Checks & tasks):

- When there are behaviours to decide, a small amber pill under the agent's run ("14 behaviours no check reads"), joined to it by a dashed line, leads to Blind spots. It moves with the run stage and is not part of the saved arrangement.
- A canvas of what a trial goes through, left to right: the tasks and configs, the agent's run, the default grader's checks in run order, and the verdict. It pans on a drag and zooms on a scroll. A stage moves on a drag; where the stages are put is kept per eval, and one button puts them back. Its tools are a rail at the middle of the left edge (`ToolRail`: a pill of round icon buttons in groups, each with its name on hover and focus): zoom in, zoom out and fit to the window; put the stages back; full screen. Full screen draws the canvas over the whole window, the tasks drawer still opens above it, and Escape or the same button leaves it. Fit starts the row to the right of the rail, so a row too wide for the window is cut at its end and not under the tools. The canvas shows no library attribution. The connections are the eval's and cannot be changed, but their lines follow the stages: a line joins the sides of two stages that face each other, and the lines from the required checks to the verdict share one run above every stage between them.
- A check shows a symbol for its type, a mark if it is required, and how many trials it failed. A required check has a second, dashed line to the verdict, because its fail settles the verdict.
- The run shows the trial count and the runs that ended in an agent or infra error. The verdict shows the graded trials by verdict, and the ungraded ones apart. Both follow the filters.
- The task list is in a drawer that opens from the tasks stage or the header: name, tags, whether it has hidden tests; the prompt opens on a click.

### Blind spots

At `/eval/blind-spots`: the behaviours of saved trials that no decision covers. A person settles each one: a check of the eval already looks at it, or it is ignored.

List:

- One line per behaviour, merged across tasks: a symbol for tool or file, the name, how many trials show it, and how those trials were graded. Most trials first, then by name.
- The outcome split is a bar with the counts beside it, in the order passed, undecided, failed. The bar's length is the line's share of all the trials the filters select. Grading errors and trials without a grade are named in muted text. A table narrower than 640px leaves out the three count columns, and the bar's hover text gives the counts, so the list does not scroll sideways in a 900px window.
- An agent chooses the names. Characters that do not print (line breaks and text-direction controls included), a backslash, and every space other than the plain one are shown as escape codes, and a run of plain spaces keeps its length, so one name cannot pass for another. This holds wherever a name is shown: the list, evidence, Decided and hover texts. A long name wraps.
- The list is in pages of 25 lines, with a choice of 10 or 50 that is kept. Under the table, at the right: "Rows per page", the position ("26 to 38 of 38"), Previous and Next. It is not drawn for 10 lines or fewer, the smallest choice, so a larger one can always be undone. The page number is not stored, and a change of filters returns to page 1. When the list shrinks past the page shown, the last page shows.

Progress:

- A large figure over the list: decided lines out of all lines, decided and to decide ("2 / 16 decided"), with a bar. A pattern counts by the lines it covers. A behaviour that is still to decide in any task counts as to decide. With no lines there is no figure.
- Under a filter the figure counts the lines of the filtered trials.
- Beside it is the file the decisions are saved to, with the full path on hover.

Incomplete records:

- Trials whose record is incomplete are listed apart, under the list: each reason with its number of trials. A trial with two reasons counts under both. No decision can cover them, and they are not in the progress figure.
- The same place says how many run folders have no `run.json`, and which files a config's `ignore_globs` keep out of every record, when there are any.

Evidence:

- A click on a line's name, or on an incomplete-record reason, opens evidence under it. One is open at a time.
- It covers one task, starting with the task where the most trials show the behaviour, and a control switches between the line's tasks. It sets the outcome split of the trials that show the behaviour beside the split of all the task's trials.
- Then the newest 5 trials: verdict, config, start time, a link to the trial, and what the trial shows. For a tool, that is its first calls (at most 3) and how many there were. For a file, it is the start of its diff with lines added and removed; a binary file, a rename, and a file the saved diff does not hold are named as such. For an incomplete record there is only the trial.

Settling a line:

- Each line has two symbols. Hover text says what each means: "Ignore: this does not matter for the eval" and "Checked by: a check in the eval already looks at this".
- Checked by opens a popup with a search field over the grader's checks in run order. The person picks one; the UI suggests none. For a grader without checks, or one the eval does not have, the popup says so and Checked by is off.
- A right click on a line opens a menu with Ignore, a Checked by submenu with the same search field and list, and, once the line is settled, Undo alone.
- A decision made on a line covers that one behaviour in every task, whatever the filters are. It is saved at once.
- A line settled during this visit stays in its place, dimmed, with its decision in words ("ignored", or the check's name, and "by" the pattern when a pattern settled it) and an Undo symbol ("Undo: put this back in the list"). For a pattern, Undo removes that one decision, which brings back every line it covers, and its hover text says so. A settled line stays there when the list loads again, which happens whenever the window regains focus. It leaves the list for Decided when the filters change or the screen is opened again.
- If a save or an undo fails, the line stays as it was and shows the server's message.

Settling several lines:

- Each line still to decide starts with a checkbox, and the header's checkbox ticks or unticks every such line on the page. A shift-click ticks the range from the last ticked line, within the page. Ticks stay when the page changes and clear when the filters change.
- While a line is ticked, a bar takes the pattern box's place above the table, so that nothing moves: how many are ticked on all pages, and how many of them are not on this one ("12 ticked, 4 on other pages"), Ignore, Checked by, Clear, and "Saved as 3 separate decisions. New files are not covered." Each ticked line gets its own exact decision, as if settled by itself. A line whose save fails stays ticked and shows the server's message, over the list when the line is on another page.
- The pattern box takes one decision for every behaviour that matches, such as `file:app/**`. `**` matches anything, `*` and `?` stay within one folder or file name, and the rest is literal; the field's hover text says this.
- Once typing pauses, the server says what the pattern covers, saving nothing: "covers 1 line, 4 trials", or for several lines only "covers 3 lines", because a sum of their trials would count a trial in two lines twice. It counts every saved trial, whatever the filters are. The covered lines that are shown stand out. When the list holds covered lines on other pages, the text goes on with those on this one ("covers 9 lines, 3 on this page").
- A pattern with a wildcard carries a warning: "Also covers matching files and tools that no trial has touched yet." One that would cover every tool, every file or both (its wildcards alone would match any tool name, or any file in a folder, so `t*` and `*:**` too, while `tool:*o*`, which asks for an o, and `file:*`, the top-level files, pass) is refused by the UI with a warning. A pattern with more than 8 `*` is refused the same way, without asking the server. Ignore and Checked by are off then, and when the pattern covers no line. A refusal by the server shows its message under the field.
- After a save the field is cleared, and the covered lines stay in place as lines settled during this visit.

Decided:

- A section below the list, closed at first. First the decided lines not already shown in the list: behaviour, how many trials show it, how those were graded (the same bar, with the counts in words), and what covers it. A line decided in only some of the filtered tasks stays in the list for the others and is listed here too, with the trials of the decided tasks and what covers them; settling it leaves it where it was in the list.
- What covers a line is "ignored" or the check's name, the pattern when the decision is one, the tasks it is limited to, and when it was made if the server has the time. A line that several decisions cover names each.
- Then the decisions that cover no line of the filtered trials, without counts.
- A decision saved from the UI, for one behaviour or a pattern, has an Undo, and undoing a pattern brings back every behaviour it covers. One from the hand-edited file has none and is marked with that file's name, because sift never writes that file.
- A decision whose check or tasks are gone from the eval carries a warning that names what is gone. It covers nothing, and its behaviours are back in the list. The section's header counts these. A decision that matches no trial says so; under a filter this is not known and not shown.

Filters: every filter of the bar, the dates included. Evidence follows them too.

States:

- Empty: no trials, no trials under these filters, or nothing left to decide. The last keeps the progress figure, the incomplete records and Decided on the screen.
- A server that refuses writes (code `remote_writes_off`) shows this at the first refused save: a line under the header with the server's message, and the settle and undo controls, ticking and the pattern box included, are off until the screen is opened again. Such a server also refuses the pattern box's coverage request, whose message shows under the field. The list and evidence keep working.
- A decisions file that cannot be read (code `decisions_invalid`) stops the list from loading. The screen shows the server's message, which names the file and the entry. The file is corrected by hand, and the screen loads again when the window regains focus.

### Threads

At `/eval/proposals`: what the person asked an agent for, and the changes to the eval that an agent proposed through `sift mcp`. Each card is one exchange between the person and an agent, which is why the screen is not named after the proposals alone. The filters do not apply. The list and the page follow the server's changes without a reload.

List:

- A board with a column for each step and its count: Asked (a request no agent has yet), With the agent (a request it has, or a proposal sent back), Waiting for you, Closed. A column with no card says what would be in it.
- The look follows Linear's board. Each column is a lane with a faint fill that reaches down the window. A card has a lighter fill, 8px corners and a hairline ring, and no line inside it. In light mode the cards are white on a grey lane.
- Every card has the same four parts: a title in medium weight, a muted description, pills, and a muted foot with the age. Title and description have at most two lines each.
- A request's title is its first sentence, and its description is the rest. Its pills are up to three of the things the person picked, with the verdicts they had. The foot also says what keeps it waiting: "Claude Code gets it with its next call" or "No agent is connected". While an agent has it the card shows the agent's avatar at the top right. An answered request has no card, because its proposal has one.
- A request's card opens the chat, at `/eval/proposals/requests/<id>`: every request of the eval as one conversation, the oldest first, scrolled to the one it was opened for. Each of the person's messages is on the right with its whole text and every pick, and under it when it was asked and the screen it was written on, as a link to that screen with its filters. The agent's answer is on the left under it, with the agent's logo and name: the reason of one that the agent closed, with trial ids as links and what stood between backticks set as code, or a button to the proposal of an answered one. A withdrawn message says so under it. Under an open message is what keeps it waiting, a button to withdraw it, and with no agent connected a prompt to paste into one. A message sent from the prompt bar while the page is open is scrolled to. While a connected agent has a request, the page shows that agent beside the conversation: its name, how long it has been connected and its latest calls to sift, as the agent line's list does. The calls are the agent's, not only those made for this request.
- A right click or a long press on an open request's card gives Withdraw, without opening the page. A refusal shows above the board.
- A proposal's title and description are the title and the reason the agent gave. One from before there were titles is split like a request. Its pill is the effect on the saved verdicts: "75 pass to fail", "No verdict changes" or "Effect not known". One that waits also has a pill with the number of signs that its check is wrong. One sent back or closed has what was written with that answer as its description, and a closed one has how it ended as its pill. The foot also has the revision.
- A proposal's card opens its page. No card can be dragged: a card's column follows its state, and it moves there when the state changes, without motion when the system asks for less of it.
- Closed shows the three closed last, then "Show 6 more" for the rest.
- Where the screen is too narrow for four columns there are two beside each other, then one, with Waiting for you first.
- With no proposals and no requests the screen gives the commands that connect Claude Code, Codex and opencode. Files that cannot be read are named above the board.

A proposal's page, at `/eval/proposals/<id>`, is headed by its title, with the file it changes below. It has two columns from a window of 1280px, and one below that:

- Left, 380px: the sentence of the intent it quotes, the reason and the comments, each with the things picked for it.
- What the person wrote has a circle before it. It is hollow and amber while the comment is open, and checked in the accent colour once it is resolved. A click resolves it, or reopens it, and then the agent is given it again. A resolved comment is muted, with who resolved it under it, in which revision and the agent's line on how. An agent is shown by its logo, and by name where sift has no logo for it. On a closed proposal the circles cannot be clicked.
- Right: the effect, one row per task with changed verdicts, each opening to its trials; how the new check answers the agent's examples, with what suggests that the check is wrong; and the diff.
- The answer is given in the bar at the window's bottom ([Writing to the agent](#writing-to-the-agent)), with icons: Reject and Accept while the bar is empty, and also Comment only and Send back once something is typed or picked. The last icon is the main one: Accept at first, then Send back. Once the proposal is sent back or closed, Send back is left out and Comment is the main one. A closed proposal has the bar for a new request in its place.
- Accept and Reject ask first, because each closes the proposal. Accept's dialog gives the lines that are added and, where saved trials have to be graded again, the number of trials, every command in full, the models and who starts it. It says so when sift cannot tell what grading would run. Reject's dialog quotes what was typed. Both say who gets that text, which is the agent that sent the last revision even when another is chosen in the bar, and name the comments that are still open. A saved grade that cannot be read leaves only the number unknown, and the page says so.
- Commands, check names, endpoints and the diff show characters that are not drawn, direction controls included, as `\u` escapes.
- A check that runs a command or calls a model has no known effect before it runs. The page shows what a try would run and has "Allow the try", which lets the agent grade a few trials without saving a grade. A command longer than nine lines scrolls inside its own box, so the button stays near. After the try the page says how many of those trials the check passed and failed.
- After an accept the page shows the regrade: the command to start it, then its progress, then the trials whose verdict changed beside what the preview expected. With no progress and no trial left to grade, it says the saved trials are graded again.
- An answer counts only for the revision on the page. When a newer one arrives, the page says so and offers it, and every answer but a comment waits until it is shown. Typed text is never lost to it, nor to a visit to another screen.
- An answer counts as not saved only when the server refused it. After any other failure the page says it is not known, reads the proposal again, and drops the notice if the answer is there. It never sends again by itself.
- With no agent connected, comments it has not received come with a prompt to paste into the agent.

### Agents

Each agent that ran trials on this eval: program, version, model, config, the 12-character id, pass rate with change, trial count. A row or card opens the config dialog (see Overview) for the agent's config, grown from the row or card, and the screen stays on Agents. An agent that ran under several configs opens its first.

- Two modes, list (the default) and grid. The choice is kept.
- List is a table with one row per agent. Grid is one card per agent, with the pass rate as the large figure.
- Both modes are in pages, with the pager of Blind spots. The list has 10 rows a page, or 25 or 50, with the pager as the last row of the table's card. The grid has 12 cards a page, or 24 or 48, which fill every row at two, three, four or six cards to a row, with the pager under the cards ("Cards per page"). Each mode's choice is kept apart. Search and the filters apply to all agents and return to page 1. The pager is not drawn when the smallest choice holds every agent.
- One toolbar holds the search, the filters and the list or grid switch. The header has no filters on this screen. In list mode the toolbar is the top row of the table's card; in grid mode it sits above the cards.
- Search keeps the agents whose program, version, model, config name or id contains the text, ignoring case. It is not part of the URL.
- Each agent has dither-kit's avatar, drawn from its id, so the same agent always looks the same. The kit picks the hue from the id too.
- A model shows its maker's mark, with the maker's name on hover: the maker is read from the model's own name (`gemini-3.8-flash`) or else from the part of the id nearest it that names a company (`nebius/zai-org/GLM-5.4`), so never from a host in front. The host is the id's first part, and only when it is one the UI knows (Nebius, opencode, OpenRouter) or the id has three or more parts. Claude and Gemini models show the Claude and Gemini marks. Only the model's own name is printed, the id's last part; the whole id is on hover and read out, and search on Agents matches it. A maker without a mark file has none, and is named in the hover text. Marks are in their brand colours; one that is a single dark shape (OpenAI, Anthropic, xAI, Z.ai) takes the text's colour. The trial screen does the same.
- An agent program with a mark of its own shows it in place of its name, with the name on hover: Claude's for `claude`, OpenAI's for `codex`, Gemini's for `gemini`. Another program, or one not recorded, prints its name behind the mark of its model's maker. The model after it on the same line then has no mark of its own where it would repeat the program's. A config's name has one mark before it, that of the agent of its newest trial under the filters, on config tiles, in the Consistency list and in the cost scatter's readout; the plot's own labels have none.

### Experiments

Each named experiment and its batches, newest first: when, trials, pass rate, change against the previous batch, outcome split. The split's column header names the three outcomes in the bars' order and colours, and wraps where the table is narrow, so the table does not scroll sideways in a 900px window. Batches with no experiment are listed as "untracked". A running batch's row has its count and no pass rate or change (see Running batches).

The table is in pages of 10 batch rows, with a choice of 25 or 50 that is kept, and the pager of Blind spots as its last row ("1 to 10 of 31 batches"). An experiment split across pages has its heading on each, counting all of its batches and trials. A change of filters returns to page 1. It is not drawn for 10 batches or fewer.

### Dashboards

A tile grid the person arranges. A custom chart is a measure, a grouping and a chart type, with a second measure for scatter and a second grouping for grid. Chart types: line, bar, dot with range, scatter, strip, split, grid, radar. Dashboards are saved separately for each eval. A tile moves by its header or its grip, and a mouse click on the grip does nothing else. A right click on the tile opens its menu; so do Enter or Space on the grip and a tap on it, since the keyboard and touch have no right click. The menu has "Edit chart" for a chart tile, then two lines of four symbols, "Move" (left, right, up, down) and "Size" (wider, narrower, taller, shorter), each symbol named in its hover text and dimmed at an edge or a size limit, then under a rule "Remove" in the fail colour. Move and Size leave the menu open, since a tile usually goes more than one step. Every item of a menu has its symbol at the left. A value that is not known prints "?": a pass rate with nothing graded, a cost that was not recorded, a model that was not reported. A dash stays for what does not apply. A grid cell draws its newest 20 trials and counts the rest, and its marks show the same hover card as the marks on Failures. A chart of failures by check counts what By check on Failures counts. Scatter dots at the same position are drawn as one dot with a count, and its readout lists each item. A config tile shows the name, average cost, pass rate, outcome split and last batch, and its expand button opens the dialog Overview's rows open.

- Scope: a dashboard can be about some of the configs. Beside its name is one button that says what it covers ("24 of 24 configs", "4 of 24 configs: haiku"). It opens the dialog "Configs on this dashboard". At the top is the field "Configs containing" with the live count; the text matches config names, ignoring case, and terms separated by commas match any of them. Below are a search field, which filters the cells and leaves the scope as it is, and Show every config. Then every config of the eval is a cell with its mark and name, in two groups: On this dashboard, then Not on it. A click, Enter or Space moves a config in or out. A cell says "added" where the config is in but the text did not match it, and "left out" where it was taken out. Arrow keys move over the cells by row and column. Escape closes the dialog and the focus returns to the button. A left-out config stays out whatever else holds. With an empty field and nothing added, the dashboard is about every config; with an empty field and configs added, it is about those. The scope narrows every tile on top of the screen's filters, the counts by check included, and hides the config tiles outside it. Changes apply and are saved as typed. A scope that covers no config puts one sentence where the tiles were.
- The button "Dashboards" at the top right opens a dialog titled "Dashboards". Its accessible name gives the open dashboard. The dialog has two parts, side by side, stacked in a narrow window. Escape closes it, and the focus returns to the button.
  - Your dashboards: one row per dashboard, with its name, what it covers ("every config", "4 of 24 configs: haiku") and its tile count. The open one is marked and has the focus when the dialog opens. A click on a row opens that dashboard and closes the dialog. Rename turns the row into a text field: Enter saves, Escape cancels. Delete asks in the row ("Delete 'haiku'?"), and the deletion can also be undone. The default dashboard has no Delete, and neither has the only dashboard. The open row has Reset to default tiles, which closes the dialog and can be undone.
  - New dashboard: the templates as cards in one radio group, each with a sentence and a drawing of its tile layout. The chosen card's inputs are below the cards, then a name field filled with the template's name, then Create dashboard. One family shows the count and the names of the matching configs. A config is picked from a searchable grid. While Create dashboard is disabled, the reason is beside it.
- A template only sets where a dashboard starts; its tiles can then be changed as on any other.

  | Template | Asks for | Tiles | Name |
  | --- | --- | --- | --- |
  | Overview | nothing | those of the default dashboard | Overview |
  | One family | the text to match | pass rate over batches, pass rate by task and config (grid), pass rate against average cost, Consistency, a config tile per config | the text |
  | Head to head | two configs | radar, pass rate over batches, both config tiles | "a vs b" |
  | One config | a config | its config tile, pass rate over batches, its grid by task | the config |
  | Blank | nothing | none | Dashboard N |

  Dashboards from One family, Head to head and One config get a config tile for each config that enters their scope, also one that first runs later. A config tile removed by hand is not added again. Reset to default tiles ends this.
- A config tile with no trial under the filters says why. While a running batch still has trials of the config to finish, it shows a working moon and the count, "2 running, 9 waiting". Under a batch filter, a config that batch did not run reads "Not in this batch". Otherwise it reads "No trials match these filters", or "No trials of this config" for a config with no trial at all.
- A line chart of a measure over batches is drawn as lanes, one for each config on the dashboard under its filters, the highest latest value first. A lane has the config's shape and name, a dithered area of its value from its first batch to its last over the batches all lanes share, with its shape at each batch it ran in, then the latest value and the change from its batch before, in points for a pass rate and in the measure's own format otherwise. The leading config is in the accent and the others are neutral. A warning mark stands beside a change between batches that ran different tasks, and beside a pass rate change with fewer than 3 graded trials on either side. A config with one batch has one mark and reads "once". A config with no value is last, reads "?", with "not graded" or "no cost" on hover, and does not open. A tile shows the lanes that fit its height and then "N more configs", which opens the tile's dialog. A narrow tile leaves out the change column and keeps the mark.
  - A click, Enter or Space on a lane grows it into a dialog for that config: a y axis, each batch by its start time with the number of tasks the config ran in it, a point for each value with nothing printed on it (the hover text gives the batch and the value, "Dec 24, 13:33: 100%"), for a pass rate a bar for the range shaky trials could move it in, and a mark between two batches that ran different tasks with the reason in words below the chart. A click on a point opens Failures for that config and batch. The header has the config's maker mark and name, the latest value, the change, and "Open config", which opens the dialog Overview's rows open. Escape returns to the lane.
- Radar is offered for pass rate by task only. Each task is a spoke and each config a dithered polygon in its series colour, with the config's shape on its corners; configs with the same rate on a spoke have their shapes side by side. The outer ring is 100%. A spoke needs a graded trial from every drawn config, and a note counts the tasks left out. With fewer than 3 spokes a sentence stands in the chart's place.
  - A tile draws up to five configs in rank order, passing over one that would leave fewer than 3 tasks in common, which the note names. The legend names the drawn ones and counts the rest.
  - The expanded chart has a time range and the config button of the line charts, and opens on the tile's five. A picked set is drawn as it is.
  - Hover or focus on a spoke reads out each drawn config's rate and "N of M passed", and a click opens Failures for that task. Long task names end in an ellipsis, with the full name on hover.
  - A tile under 240px high leaves out the legend and the note, and one under 280px wide asks to be widened.
- Consistency: the chart of Failures, the same colours and clicks. The tile draws the rows that fit it and counts the rest ("13 more"), which opens the expanded view. In the chart builder's preview nothing can be clicked.
- The expanded Consistency chart lists every config and scrolls down, over the chosen time range. A config's name there is a link to Failures with that config filtered.

### Settings

- Theme: accent presets, periwinkle and lavender to start.
- Mode: dark or light. It is the same saved value as the sidebar's switch.
- Regression threshold, default 5 points. It sets the UI's warning marks only.
- Show the provider a model was run through, off by default: the host's logo (Nebius, opencode, OpenRouter) after the model's name, with its name on hover, or the name for a host without a logo.

What the UI keeps goes into two files that `sift serve` reads and writes, with a copy in the browser's storage:

| File | Holds |
|---|---|
| the person's (`/api/preferences`) | `settings` (the values above), `sidebarCollapsed`, `agentsView`, `pageSizes` |
| the eval's (`/api/evals/<name>/settings`) | `dashboards`, `cardViews`, `overviewLayout`, `overviewView`, `evalLayout` |

- The file wins over the browser when it is read. A value the browser holds and the file lacks is added to the file, which is how settings kept before the files existed move into them.
- A change is saved after a short pause. Where the file changed since it was read, the file's values are kept except those changed in this browser.
- Where a file cannot be read or written, the UI keeps working from the browser's storage and does not write over the file. The screen's last line says where the settings are kept, and the reason when it is the browser only.

## Writing to the agent

Every screen of an eval has a prompt bar at the bottom centre. At rest it is one slim line: the connected agents' avatars, the text, Pick and Send. It grows while it has the focus or holds something. The screen leaves room under its content, so the bar never covers the end of it. Its controls are icons that give their names on hover, and it holds no sentence of explanation.

- A click on the avatar of the one connected agent opens its last actions, as in the title row. With none there is a dashed circle, and its hover text says that sift keeps the message until an agent connects.
- With several agents connected, a click on the avatars lists them, each with what it does now, and chooses who gets the message. "Whoever calls sift first" is chosen at the start. On a proposal it is the agent that sent the last revision, while that one is connected. The bar then shows only the chosen agent's avatar and names it. The choice stays for the next message. When the chosen agent disconnects, the bar goes back to all of them.
- A message goes with the screen it is sent from and that screen's filters, which the agent gets as the screen's path. While the bar is grown, its first chip names them, as "Failures · config codex-low", and has no cross. A trial's screen is named by its task and config. Filters in the address of a screen with no filter bar are left out of the name.
- Send saves a request ([Threads](#threads)). For ten seconds the bar says who it went to. With no agent connected a second icon also copies a prompt for the person's own agent.
- The bar's Threads icon, before Send, opens the Threads board from every screen of an eval. It carries the amber number of proposals that wait for the person's answer, and its hover text says "Threads: 2 wait for you".
- From the moment a request is sent until an agent answers it or the person withdraws it, a pill over the bar shows the newest open request on every screen: its first sentence and where it is ("With Claude Code", with the agent's avatar, or what keeps it waiting). A click opens the request's page. With more open requests a second pill, "+2", opens Threads. The pills do not show on Threads or on that request's own page.
- A right click on a thing that can be picked opens a menu. "Ask Claude Code about this" puts the thing in the bar and the cursor in the text. For a thing that is already there the menu offers to take it out. Where the thing holds a link the menu also has "Open in a new tab" and "Copy link". Selected text and everything that cannot be picked keep the browser's menu, and a chart on Dashboards keeps its own.
- Pick turns picking on until Escape or a second click. The thing under the pointer, or under the keyboard's focus, gets a frame with its name, and a click attaches it in place of using it. A second click takes it out. What is attached stays outlined. The sidebar and the bar work as always, and picking stays on when the screen changes, so things from several screens can go into one message. One message takes 50 picks and about 400 trials.
- What can be picked by its data: a cell of By task (all of its trials), a finding, a check, a task, a config, a trial that a proposal names, and the lines of a proposal's diff, which are also picked by dragging. Anything else attaches its text and the name of the screen. A pick never holds a picture or a selector.
- Each attached thing is a chip with a verdict mark, its name and its counts. It opens to the list of its trials, where some can be left out, and to "Show it on the page", which goes to the screen and filters it was picked under. After four chips the rest fold into "N more".
- A trial deleted since it was picked is named in the chip and not sent.
- Ctrl+Enter, or Cmd+Enter, presses the main button. Enter is a new line. Escape stops picking first, then leaves the text.
- A message that is not sent stays in the bar while the person visits other screens. A reload loses it. A send that is still on its way goes on when the person changes screens, and the next screen's bar says how it ended.

## Expanded chart

Every chart tile opens in a dialog over the dimmed screen: time range (7d, 30d, 90d, all), a choice of which series are drawn, axes, the previous batch as a dashed line where it applies, a crosshair with each series' value and trial count, and a click on a point that opens its trials. The dialog grows out of its tile and shrinks back, in about 300ms.

- The dialog of a line tile on a dashboard draws lanes for every config in scope, scrolling inside the dialog, over the chosen time range. A lane there grows as it does on the tile.
- The failures and trials forms of a pass rate, and the radar, have one button that says how many configs are drawn ("5 of 15 configs"). It opens a searchable grid, three configs to a row in rank order, each cell with the config's shape, its name, its pass rate in the chosen time range and a check when it is drawn, with "Top 5" and "All" above it. The arrow keys move by row and column. The dialog opens on the top five, and a legend names the drawn ones. Scatter and consistency charts label each config directly.
- A pass rate axis, of lines or of a grown lane, always runs from 0 to 100%.
- A pass rate dialog has a switch: lanes, failures, trials. Each choice is an icon whose name shows on hover and is its accessible name. The config choice applies to failures and trials, and the time range to all three. It opens on lanes. A change of form in the dialog does not change the tile's unless the view is kept. A later choice of configs or range does not change the form. A line tile of another measure has lanes only.
- "failures" draws the share not passed as dithered bars, a group for each batch in time order. A group holds the shown configs that ran in that batch, each with its shape on top. A config that ran and failed nothing has its shape on the baseline, and one that did not run takes no room. The axis starts at zero and ends at a round number above the largest value, never below 10%. A batch where no shown config ran is left out. The readout gives each config's share and "N of M passed", and in the dialog a click on a bar or its shape opens those trials. The tile's bars open nothing and are not buttons.
- "trials" draws a row for each shown config in rank order: a mark for each trial, oldest first, with a wider space between batches and the trials of no batch last, then "N of M" graded trials passed and the pass rate. A passed trial is dithered in the config's colour, a failed one solid red and taller, an undecided one outlined in amber, and one with no verdict dashed. A mark has the trial hover card and opens its trial; each row is one tab stop. A row that does not fit draws its newest trials and counts the rest as "+N". The count is of trials and the rate is the mean over tasks, so the two can differ, as the rate's hover text says.
- The by-check dialog has no time range in v1: its counts come from the summary, and each range would need a summary request of its own.
- A dialog opens at "all" every time, or at the range kept for its card, so it starts with the figures its tile shows.
- The pass rate against cost dialog on Overview has the config button too. It opens on every config, and "Top 5" picks the first five.

## Trust marks

A number gets a warning mark only when shaky trials could change the conclusion, or when it is a change that compares different tasks.

- Shaky trials are stale ones, undecided ones, and graded ones whose record gap could change the verdict (`record_gaps` on the trial list: timed out, diff truncated, diff capture failed). Each trial counts once.
- "No steps recorded" is not shaky: a runner without step recording gives every trial that gap, which would put a 0 to 100% range on every rate. A check that needs steps (a trajectory check, or a judge check given the step summary) grades such a trial as an error, which is in no pass rate. The trial screen still shows the gap.
- Ungraded and errored trials are in no pass rate, so their gaps move no range. A stale trial is the exception: it is shaky whatever its old grade was, an error included, because a new grade could be a pass or a fail.
- The range runs from the pass rate if every shaky trial failed to the pass rate if every one passed.
- Mark the rate when the range is wider than the threshold.
- Mark the change arrow instead when the range crosses the value it is compared with.
- Also mark the change arrow when the two batches graded different sets of tasks. The figure stays as computed. The mark's reason reads "8 tasks before, 3 other tasks now" when none are shared, "8 tasks before, 3 of them now" when the last ran a subset, and "3 tasks before, 11 now, 3 shared" otherwise. A task counts when it has a graded trial. Experiments and Agents put several configs behind one change, so they compare pairs of config and task: on Experiments the batch's configs against each one's previous batch, on Agents the agent's last batch against the one before. When the pairs differ but the tasks of all configs together do not, the reason reads "4 of 6 configs ran different tasks before", or "1 of 2 configs ran in only one of the two batches" when a config is missing from one side. A change marked for this and another reason has one mark that lists both.
- Mark any number built on fewer than 3 trials. A change is built on two batches, so either one being that small marks it.
- When a rate and a change on one tile cover different trials (a config tile's large figure against its last-batch line), each carries its own mark, with reasons counted over its own trials.
- Below those lines there is no mark; the range still shows as a faint band on a bar.
- The mark opens the list of reasons with counts.

## Cost

A bare figure: the mean of `cost_usd` over trials that have one, shown in US dollars as recorded. Under one dollar it keeps two significant digits (`$0.013`); from one dollar up, two decimals. Hover text names it as the average cost of one trial.

## Motion and states

- The chart dialog grows from its tile, the sidebar collapses by width. Under reduced motion each switches instantly.
- Every screen has a loading state built from Skeleton in the shape of its content, an empty state that says what is missing, and an error state that shows the server's message.
- When a refresh fails after figures have loaded, the screen keeps them and says so in a line under its header, with the server's message.
- A screen that fails to draw shows a message in its place; the sidebar stays usable.

## Data

Every source but `/api/evals` is under `/api/evals/<name>/`.

| Need | Source |
|---|---|
| The evals, what a card and the switcher show, the folders that take a new eval | `/api/evals` |
| Creating an eval | `POST /api/evals` |
| Pass rates, counts, per-task and per-check tallies | `summary`, filtered by `batch`, `experiment`, `agent` |
| Trials with verdict, cost, start time, batch, experiment, agent | `trials` |
| One trial: checks, diff, trace, run record | `trial/<task>/<config>/<trial>` |
| Change against the previous batch, average cost, time series | Computed in the UI from `trials` |
| Check order, type and required mark; task prompt, tags, hidden tests | `definition` |
| Date range | `since` and `until` on the summary and the trial list |
| Running batches | `batches/progress`, again on `batches` and `trials` from `/api/events` |
| Behaviours to decide and decided, with their verdicts, and incomplete records | `undecided/grades` with `decided=1`, filtered by `task`, `config_slug`, `batch`, `experiment`, `agent`, `since`, `until` |
| What a trial shows of a behaviour | `undecided/evidence` |
| Decisions from both files; saving and removing one | `decisions`, `decisions/remove` |
| What a pattern would cover | `decisions/coverage` |

## Served by sift, not yet used by the UI

Still to come from sift: a batch record at batch start.
