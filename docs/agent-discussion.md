# Agent access discussion

Working notes on how an agent uses sift through an MCP server, and how a person follows and steers it. This file tracks where the discussion is and what has been settled, as [ui-discussion.md](ui-discussion.md) does for the UI. The work is tracked in [issue 191](https://github.com/NovusEdge/sift-eval/issues/191), one issue for each part.

Version one is built, and real agents have gone through the whole loop with it ([#197](https://github.com/NovusEdge/sift-eval/issues/197)). The rest of this file is not built.

## Order

1. **Actions:** everything an agent should be able to do, before any scoping. *(drafted, not confirmed line by line)*
2. **Seeing and steering:** what a person sees of a working agent and what they can tell it. *(settled in outline)*
3. **Permissions:** what an agent may do without asking. *(settled in outline)*
4. **Version one:** the first slice to build. *(settled)*

## Status

| Topic | Status |
|---|---|
| The list of actions | Drafted. The user has not objected to a line or added one |
| An indicator of what the agent is working on | Settled: yes, and the person can steer from it |
| Permission modes with allow, ask and deny lists | Settled |
| Discussion between person and agent | Settled for now: comments on a thing, and moving to the agent's own program |
| A chat bar in the UI | Put off |
| A bar for writing to the agent about things picked on the page | In discussion: see [Writing to the agent from any screen](#writing-to-the-agent-from-any-screen) |
| Showing the agent on the thing it reads | In discussion, with the bar |
| Version one | Split into seven parts, tracked in [#191](https://github.com/NovusEdge/sift-eval/issues/191). All are built. The last was a full loop with real agents: see [The full loop with open models](#the-full-loop-with-open-models) |
| Where proposals and the connected agent show in the UI | Settled from drawings: see [Version one in the UI](#version-one-in-the-ui) |
| A special interface for web or computer-use agents | Proposed: none. The user has not answered |
| How an idle agent hears a message | Open |

## What the user said

All on 2026-12-25.

- On the order of work: "lets define what atomic actions an agent should be able to do first? I dont wanna scope prematurely, lets first think of an end state, define ALL the things an agent should possibly be able to do and THEN scope".
- On visibility: "do we want to interface or expose something for computer use agents or like something for web-agents? or do we have something akin to doop where we have an indicator of what the agent is working on, something visual".
- On watching only, or steering as well: "yeah steering too".
- On permissions: "we ought to take inspiration from how claude code does its modes", with "a allow/disallow list for auto maybe so that its easier for people to customize as well".
- On discussion: "for discussions between the human and agent, we prolly want some kinda like back and forth system? or then we ask the user to take it to their claude or whatever seems to be connected?"
- On a chat bar: "basic discussion can be done as is on the sift UI", then "lets not do chat bar just yet".

## Why an MCP server at all

An agent with a shell can already do most of the work through the CLI: `sift guide` teaches it the order of work, and nine commands print JSON. A server that only wraps those commands helps clients without a shell and nobody else. It has to earn its place with what the CLI does not do: list saved trials by verdict, show evidence for a behaviour, propose a change to a person, and carry the person's answer back.

## Actions

One action has one effect on one thing. **CLI** and **server** mean sift does it there today, **files** means the agent reads or edits files itself, and **none** means it does not exist.

| Understand the eval | Today |
|---|---|
| List evals; read one's tasks, configs, graders and checks | server |
| Look up what a key or check type does | CLI guide, web docs |
| Read the intent: what a good outcome is, apart from the prompt | none |
| Read a canvas sketch | none |

| Shape the eval | Today |
|---|---|
| Create an eval; add a runner | CLI |
| Add, change or remove a task, config, check or hidden test | files |
| Write or revise the intent | none |
| Validate the files; confirm that a do-nothing trial fails | CLI |
| Add a run that is wrong on purpose, and confirm it fails | none |
| Preview a check on saved trials without saving grades | none |
| List the verdicts an edit changed | none |

| Run and grade | Today |
|---|---|
| Estimate a run's cost and time | none |
| Start trials | CLI |
| Follow a batch; stop a batch by its id | none |
| Grade, regrade or reparse saved trials | CLI |

| Investigate | Today |
|---|---|
| List trials by verdict, task, config or batch | server |
| Read a trial's record, grades and trace | CLI, server |
| Read a trial's diff | server |
| Read only part of a trace | none |
| Search across all traces and diffs | none |
| Compare two trials of a task | none |
| List behaviours no check reads | CLI, server |
| Get the evidence for one behaviour | server |

| Conclude | Today |
|---|---|
| Get pass rates; compare configs; apply a gate | CLI |
| Have a judge model compare two configs' trials | CLI |
| List where people and grades disagree | CLI |
| Ask whether a number is safe to quote, and why not | none (a manual list in the guide) |

| Work with the person | Today |
|---|---|
| Propose a check, task, decision or intent change | none |
| Preview what a decision would cover | server |
| Save or remove a decision; review a trial | server, recorded as a person's |
| Flag a trial, or ask a question | none |
| Read comments and answers, and reply | none |
| Leave a finding attached to a trial or batch | none |
| Set a status; point the person to a page | none |
| Build a dashboard | server, by writing the UI settings |

| Manage sift | Today |
|---|---|
| Show the installed version; check for an update; update | CLI |
| Start the UI | CLI |

Left out even in the end state: deleting trials, editing a saved trace or grade, accepting its own proposal, and reviewing a trial under the person's name. An agent with a shell can do these by editing files. The server can withhold them and cannot prevent them.

## Seeing and steering

Settled: the UI shows what a connected agent is working on, and the person steers from there.

- **Presence:** each agent has a name and an avatar, shown on the thing it is working on.
- **Activity:** a live list of actions, each linking to its page. sift records it when its own tools are used. The agent's own status line is shown apart from it, as a claim.
- **Steering:** comment on a trial, check, task, proposal or batch; accept, reject or send back a proposal; answer a question; hand over work; set a spending limit; stop a batch. Stopping a batch and holding the limit are done by sift, not by asking the agent.

sift cannot see edits made with the agent's own file tools. It can see that a file changed, not who changed it.

## Permissions

Settled: a mode for each agent session, after Claude Code, with rules on top.

| Mode | Change the eval | Spend money (trials, judge calls) | Decisions and intent |
|---|---|---|---|
| **Plan** | propose only | no | propose only |
| **Ask** (default) | asks | asks | asks |
| **Accept edits** | yes | asks | asks |
| **Auto** | yes | up to the person's limit | asks |

- Reading, validating and free previews are allowed in every mode.
- Decisions ask in Auto as well, because "ignore this behaviour" is the one action that takes a problem off the person's list. A rule can allow it.
- Allow, ask and deny rules name an action and can narrow it, for example to one config. Deny wins over ask, and ask over allow. Deny and ask hold in every mode, allow in every mode except Plan.
- The person changes the mode in the UI. The agent can read its mode and has no tool to change it.
- The person's rules are in sift's configuration folder. An eval may carry ask and deny rules only, so that a downloaded eval, or an agent that edits the eval folder, cannot grant anything.
- The spending limit needs a count of trials beside the amount, because some trials report no cost.
- No bypass mode: Auto with a high limit covers a run with nobody present and still has a cap.
- When nobody is there to answer, the agent is told that the request is waiting and can go on with other work.

## Discussion

Settled for now:

- A comment thread belongs to one thing: a trial, a check, a proposal or a batch.
- sift stores and delivers messages. It runs no model of its own.
- **Continue in your agent** copies a prompt that names the thread, for any program connected to sift.
- When the discussion happened elsewhere, the agent posts the outcome to the thread, marked as the agent's summary.

Put off: a chat bar. The form discussed was that sift starts the person's own agent program (Claude Code, Codex) with their login and only sift's tools, sends along what is on the screen, and offers a command that reopens the conversation in the terminal. Adding it later changes none of the above.

### Writing to the agent from any screen

Raised on 2026-12-25, after the proposal screens were built: "an agent prompt composer bar at the bottom for comments with agentation-like thing to be able to point and click anywhere on the page to tag that and the data within", perhaps "a ui-wide feature", and "mostly a one way thing to attach comments and whatnot but later perhaps it can be something more".

| A message that | First version | Why |
|---|---|---|
| Asks for a change: pick two passing trials on Failures, write "these copy the price rule, they should fail" | Yes | It ends in a proposal, which has its screens |
| Comments on a proposal: pick a line of the diff or an example | Yes | It joins the proposal's thread |
| Asks a question: "why does this fail 54 trials?" | Later | The reply needs a place in the UI, and that is the start of a chat |

The user agreed to the first two ("1 and 3 would be best"), and to where a request shows ("yes lgtm"): a first group in the Proposals list, "Asked". Its row carries the person's sentence and the picked things. It waits for the agent, then says that the agent is on it, and the proposal replaces it under "Waiting for you", with the sentence at the top of its page and the picked trials as its first examples. The agent can close a request with a reason, and the person can withdraw it.

After seeing that list drawn, the user asked for a board in the style of Linear instead. It has four columns: Asked, With the agent, Waiting for you and Closed. A request the agent is on moves to With the agent. The user then asked to look at Linear itself for the columns, so each is a lane with a faint fill down the window, and its cards have a lighter fill, no line inside and pills for the picked things. They then asked for "a title and a short desc" on each card, so an agent now gives every proposal a title, and a request's first sentence is its title. Cards cannot be dragged, because a move to Closed could mean accept, reject or withdraw, and an accept can start commands.

The parts come from component libraries, as the user asked, and all use Base UI as the rest of the UI does:

| Part | Component |
|---|---|
| The bar | shadcn [Input Group](https://ui.shadcn.com/docs/components/base/input-group), already in the UI |
| A picked thing | shadcn [Attachment](https://ui.shadcn.com/docs/components/base/attachment) |
| The trials in a pick, opened with a click | shadcn [Popover](https://ui.shadcn.com/docs/components/base/popover) with [Checkbox](https://ui.shadcn.com/docs/components/base/checkbox) rows |
| Key hints | shadcn [Kbd](https://ui.shadcn.com/docs/components/base/kbd) |
| The button growing into the bar | Motion [layout animation](https://motion.dev/docs/react-layout-animations), already in the UI |

The picking has no library that fits. Two searches on 2026-12-25 found [pick-dom-element](https://github.com/hmarr/pick-dom-element) (no Escape, no release since 2023) as the closest to hovering and clicking, and [@viselect/react](https://github.com/simonwep/viselect) for dragging a box over many things. Neither saves much over about 50 lines of our own. A drag box, if it is ever wanted, is the reason to take the second.

The bar is drawn on the canvas page "Open: writing to the agent". Agreed on 2026-12-25:

- A click on a cell of By task picks all of its trials. The chip opens to a list where some can be left out.
- On a proposal, Accept is the main button until something is typed or picked, and then Send back is: typed text usually asks for a change, and an accept can start commands. The buttons keep their places.
- There is no drag box over many things. Several are picked in a row, and only lines of a diff are picked by dragging.

Agreed when the user approved building it ("go for it"), in two parts: requests first, then the bar and the picking. Both are built, and [ui-spec.md](ui-spec.md#writing-to-the-agent) says how they work.

- A pick attaches the thing's id and values (trial, check, task, diff line), not a selector or a picture. A pick of something sift has no data for attaches its text, the screen and the filters.
- Picked trials can become the proposal's examples, with the answer the person expects.
- The bar is folded to a button on most screens, and open on a proposal's page, where it takes the place of the comment box.
- An agent gets a message with its next call. Until then the bar says that it waits, and offers the text to copy.
- The bar is built from the UI's own parts. The licence of the `agentation` package restricts competing products, so it is a reference for the picking only.

## Version one

An agent reads failing trials and the behaviours no check reads, then proposes a change to a grader. The person sees the reason, the diff and the verdicts it would change, and accepts it, rejects it or sends it back with a comment. After an acceptance the saved trials are regraded. No tool starts a trial or changes the eval by itself, so the permission modes come with a later version.

- **Stack:** FastMCP for `sift mcp`, FastAPI for `sift serve`, pydantic models shared by both, and server-sent events for live updates.
- **Proposals** are files in the eval folder. Each holds a list of file changes, so that a sentence of `intent.md` and the check that enforces it can later be accepted together.
- **A trial that loads the server:** `sift mcp` refuses to start in a trial's workspace. Claude Code, Codex, opencode and pi were each tried on 2026-12-25, and all four start a server in the folder the agent works in.

### Version one in the UI

On 2026-12-25 the user picked from three drawings of each part, "1B, 2B (but i think we need to rethink the tab format, I think a sidebar tree would be much better for the tabs), 3C", and approved the finished drawings the same day. [ui-spec.md](ui-spec.md) says what was built.

| Part | Picked | Not picked |
|---|---|---|
| The connected agent | A line at the right end of every screen's title row, which opens the agent's actions | A row at the bottom of the sidebar; a mark on the thing the agent works on |
| Where proposals are | A third view of Eval. The views are rows under Eval in the sidebar, in place of tabs | A screen of their own in the sidebar; a panel that opens over any screen |
| The rows on other screens | Folded, with the number of waiting proposals on the Eval row ("fold") | Always open |
| A proposal's page | Two columns: the reason, the comments and the answer at the left, the effect and the diff at the right | The effect first, then the rest below it; the diff first |

### Tried with real agents

On 2026-12-25 a draft of the server ran against a copy of the sample eval, with a script in the person's place. Claude Code 2.1.355 took 64 seconds to propose a check, get it sent back, revise it and have it accepted. Codex 0.179.0 took 96 seconds.

- Comments sent beside a tool's result reached the model in both.
- Codex asks before each call of a tool that does not say it only reads, and `codex exec` refuses such a call. The reading tools now say so. `regrade` replaces saved grades, so Codex asks for it until the person's settings allow it.
- The preview compared no trial, because a grade counts as stale once its eval has been copied to another folder and the grader has an `exec` check ([#204](https://github.com/NovusEdge/sift-eval/issues/204)).

### The full loop with open models

Later on 2026-12-25 three open models worked through opencode 1.18.33 on a copy of the sample eval with 66 graded trials. They had no tools but sift's. Another agent answered in the browser in the person's place, and the user sent one request of their own.

| Model | What it did |
|---|---|
| DeepSeek V4.1 Flash | Proposed a check for "a rule lives in one place", was sent back once, dealt with both comments in revision 2, and regraded after the acceptance |
| Qwen3.8 27B | Read the same logs of one trial over and over, in two runs, and proposed nothing |
| DeepSeek V4 Pro | Took over the two requests that Qwen's session had left, and closed both with a reason |

- The regrade changed four trials from pass to fail. On the 15 trials of the try, the check gave the same answer in the regrade.
- DeepSeek V4 Pro was asked for a check that fails an endpoint without tests. It read the trials, found none that the check would fail, and said so in place of proposing one.
- Qwen made 230 reads of three short logs in its first run, and each succeeded. sift does not notice an agent that repeats itself, and the agent's line counts no further than 50 calls.
- The user picked a task and asked about its warning. The agent got the task's name only. A pick now carries the warning's reasons.
- An agent killed in the middle of a regrade left the list after one second. Its server finished the trial in hand and stopped, with 16 of 66 graded. A new session graded the other 50, wrote none of the 16 again, and ended with the same verdicts as the first regrade.
- An opencode trial whose workspace registers `sift mcp` got no sift tools: the server refused with exit code 2. Neither `sift run` nor the trial's record says so.
- The rest of what the runs found is in the changelog of the same day: the note of a failed command, the size of an unanswered wait, and what the page says after a try.

A check with a command has no preview, so no run compared a preview's verdicts with those of the regrade.

## Risks

- **The agent under test can get the server.** With `agent_settings = "user"` a trial loads the person's own MCP servers. A server registered in the evaluated repository's `.mcp.json` loads under `isolated` too, because the workspace's own files still do. Through it the agent could read the grader.
- **Another program can pose as the person.** Everything runs as one user, so a trial without a sandbox can write any file or call any local address that sift uses. An access token was proposed on 2026-12-25 and dropped: a program that can read the person's files can read the token as well. A sandbox is the only thing that rules this out.
- **Text from a trial reaches the working agent.** A trace or a diff can contain instructions written by the agent under test.

## Open questions

- How does an idle agent hear a message? MCP delivers it with the agent's next call, or while a waiting call is open. Waking a stopped agent depends on its program.
- Does the action list miss anything, or hold something that should go?
- Should web and computer-use agents get anything beyond the UI as it is? The proposal is no: the pages have addresses, and MCP serves an agent better. WebMCP, which lets a page offer tools to an agent in the browser, is worth looking at again if Firefox and Safari take it up.
- How do the canvas sketch and the intent reach the agent? Each needs its own design first.

## Left out

- Evaluating web or computer-use agents with sift. That needs checks that read screenshots and page state, and is a separate subject.
