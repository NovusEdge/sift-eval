# Eval canvas, part 2

Part 1 (PR #347) lets a person sketch on the Eval screen's canvas and send cards to the agent through the prompt bar. Part 2 closes the loop: the agent answers rough cards with proposals, each card shows where its proposal stands, the person accepts on the canvas, and an accepted card folds into the stage it became. It also lets a new eval start blank. The server side is built; the UI is not.

New kinds of proposal (configs, check order, the agent reshaping the sketch) are out of scope and get their own spec.

## Terms

| Term | Meaning |
|---|---|
| Rough card | A card in `canvas.sift` that no proposal names |
| Answered card | A card that one or more proposals name in their `cards` list |
| Folded card | A card whose latest proposal was accepted. It stays in `canvas.sift`, hidden on the canvas |
| Stage | One of the eval's own steps: tasks, configs, run, a check, the verdict |

## What exists today

- `canvas.sift` holds cards, links and pins. The UI writes it through `PUT /api/evals/{name}/canvas` with an ETag. The agent writes `canvas.sift` only through `edit_canvas`, under the rules in [canvas-primitives-spec.md](canvas-primitives-spec.md); part 2 itself adds no agent write.
- `read_eval` returns the canvas. A canvas pick in the prompt bar is never sent as trial text.
- Three MCP tools make proposals: `propose_change` (a grader, optionally with `intent.md`), `propose_hidden_tests` and `propose_task`. None of them names a card.
- `propose_task` refuses a workspace that no task of the eval uses (`_require_known_workspace` in `new_tasks.py`). An eval with no tasks therefore never gets its first task.
- The New eval dialog creates from the templates `coding-agent` and `python-agent` (`new_eval.py`).

## Design

### 1. A proposal names the cards it answers

The three propose tools take an optional `cards: list[str]` of card ids. The server checks that each id is in the eval's `canvas.sift`, and refuses an unknown id with a message that names it.

On a proposal, and on each revision of it, the server keeps a copy of each named card's title and text, as they were when the proposal was made:

```json
"cards": [{"id": "c-4f2a", "title": "rate limit", "text": "429 after 10 requests"}]
```

A revision without `cards` keeps the list the one before it had, the same rule `new_intent` follows. The copy keeps a folded card's words even if the person later edits or deletes the card.

The proposal list and the proposal page carry `cards`. No new route.

### 2. A card's state comes from the proposals

The UI works a card's state out from the proposal list. Nothing is added to `canvas.sift`.

| State | When | On the card |
|---|---|---|
| rough | no proposal names it | as in part 1 |
| proposed | its latest proposal is open | the proposal's number, its title, and its machine checks |
| sent back | its latest proposal was sent back with a comment | amber, with the first line of the comment |
| rejected | its latest proposal was rejected | the person's words, with "rejected" and the reason |
| not done | the request that held it was closed without a proposal naming it | amber, with the agent's reason from `close_request` |
| folded | its latest proposal was accepted | hidden |

"Latest" means the proposal named the card most recently, by revision time. When a card is in two open proposals, the card shows the latest one and a count ("2 proposals").

The machine checks on a proposed card are those the proposal page already shows: the do-nothing run fails, the reference patch passes, the known runs hold, and how many saved verdicts change.

The not-done state needs a request to know its cards. A request already holds its picks, so a request whose picks include canvas cards knows them, and `close_request` marks every card of the request that no proposal of that request names as not done.

### 3. Accepting on the canvas

The wheel of a proposed card gains three actions:

- Accept (N, the main action) opens the existing accept dialog for that proposal.
- Open proposal goes to the proposal page.
- Send back opens the comment box of the proposal page in a dialog.

Accept and Send back call the routes the proposal page calls. Accept on a sample eval stays disabled, as every edit there is.

### 4. A folded card lives on in its stage

After acceptance the card is hidden. The stage the proposal changed (a check for a grader change, the tasks stage for a new task or hidden tests) shows, in its dialog, a section "From your cards" that lists each folded card's words from the proposal's copy, with a link to the proposal.

`read_eval` marks each card with its state, so the agent sees which cards are done:

```json
{"id": "c-4f2a", "kind": "check", "title": "rate limit", "text": "...", "state": "folded", "proposal": "p-12"}
```

Links and pins of a folded card are hidden with it. A rough card linked to a folded card shows the link going to the stage the folded card became.

The person can bring a folded card back with Show folded cards in the rail's + menu, which lists them and puts one back on the canvas as rough. Its file is unchanged, since only the card is hidden.

### 5. A blank start

The New eval dialog gains a third choice, Blank, beside the two templates. Blank asks for:

- the repository: a folder path or a git URL, with an optional `@ref`;
- the agent, as the coding-agent template asks;
- the command that runs the repository's tests, such as `pytest`.

sift writes `eval.toml` with that repository as the eval's workspace, one config for the agent, one grader with one `command` check that runs the test command, and an empty `canvas.sift`. A git URL is cloned into the eval. The eval opens on its canvas.

`eval.toml` gains an optional top-level `workspace`. `_require_known_workspace` accepts it beside the workspaces the tasks use. `sift run` and the grader do not read it: a task still names its own workspace.

The New eval route takes `template: "blank"`, `agent`, `workspace` and `test_command`. It refuses a blank eval without any of them, a workspace that is neither an existing folder nor a git URL, and a test command that does not parse.

### 6. Starting from a template

There is nothing new to build here. A template's task, config and checks are an eval like any other, so they show as stages. A rough card beside them is sent and answered as on any eval.

## Agent guide

`guide.md` and the tool descriptions say:

- Name the cards a proposal answers in `cards`.
- One proposal may answer several cards, and one card may need several proposals.
- When a card asks for something no tool can propose (a config, a new check order), say so in `close_request` and leave the card out of every proposal.

## Errors

| Case | Behaviour |
|---|---|
| `cards` names an id that is not in `canvas.sift` | The tool refuses and names the id |
| The person deletes a card that an open proposal names | The proposal keeps its copy. The proposal page shows the card's words under "From a card since removed" |
| `canvas.sift` is missing or broken when a proposal names cards | The tool refuses, as for an unknown id |
| Two tabs: one accepts while the other edits the card | Accepting does not write `canvas.sift`, so the edit saves. The card stays folded, and its edit shows when it is brought back |

## Review Focus

1. A proposal revised many times, with `cards` changing between revisions: the card shows the latest revision's list, and a card dropped from the list goes back to rough.
2. A card named by two proposals, one accepted and one still open: it shows proposed, not folded, because the open one is the latest.
3. An eval switch during an accept: the canvas reloads the proposal list and folds the card without a page reload.
4. A blank eval whose repository is a git URL with an `@ref`: `propose_task` accepts it with and without the ref, as it does for a task's workspace.
5. A request that held cards and was closed after one proposal answered some of them: only the cards no proposal names turn not done.

## Tests

- Server: `cards` is checked against the canvas, copied on proposal and revision, and kept across revisions without it. `close_request` returns the request's unanswered cards. `read_eval` gives each card's state. A blank eval is created, and a first task proposal on its declared workspace is accepted.
- UI, pure functions: a card's state from a list of proposals, covering every row of the state table and the five Review Focus cases.
- Browser: send a rough card, get a proposal from a stand-in agent (`demo-agent`, no model), accept on the canvas, see the card fold into its stage, and bring it back.
