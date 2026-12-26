# sift narrowed to the canvas

Raised by the user on 2026-12-26: cut sift down to what makes evals iterative. A person sketches an eval on a rough canvas, an agent turns the sketch into a real eval, and observations of the trials show what to change next. This note is a proposal. Nothing in it is decided until the user says so.

It follows the loop in [north-star.md](north-star.md): what changes from round to round is the eval, not the agent under test. The canvas design itself is in the section "A canvas to sketch a new eval" of [ui-discussion.md](ui-discussion.md) and on the Doop page "Open: sketching an eval".

## Two screens

| Screen | What it holds | Where it comes from |
|---|---|---|
| Eval | The editable canvas, opened first; Table stays as a switch | The Eval screen and the canvas design |
| Observations | How good the agent is, where it fails, what no check reads | Overview's cards, Failures' findings and By task table, Blind spots (not drawn yet) |

Observations also gets a Rounds card, between Overview's cards and the findings. A round is one version of the eval, named by the eval hash each batch already records. The card regrades the same saved trials under each version and lists, per round, the change that made it, how many verdicts turned pass to fail and fail to pass, and whether the known runs held. A proposal not yet accepted shows as the next round, dashed. Rounds takes the place of the Experiments screen, whose comparison is between agents.

Agents stays out of the nav as well. Its config dialog, with the radar and the copy-id button, opens from a config's cell on Observations.

Threads stay reachable from the prompt bar, as now. Settings moves to the icon row at the foot of the sidebar.

Drawn on the Doop page "Open: sift narrowed to the canvas", with the `CoreSidebar` component.

## What leaves the nav

| Screen | Lines on main | What happens to it |
|---|---|---|
| Dashboards | 5,343 | Hidden. No step of the loop reads it |
| Overview | 4,088 | Its cards move to Observations unchanged, including the radars the user asked for |
| Failures | 2,479 | Its findings and By task table move to Observations |
| Agents | 806 | Hidden. A config filter on Observations covers it |
| Experiments | 560 | Hidden. The experiment filter stays on Observations |

On 2026-12-24 the user kept all 23 blocks a prune proposed. That prune was about trimming each screen; this one is about the product's focus, which is a new reason.

Hidden means out of the nav and the router, with the code left in place. The code is deleted once the canvas is built and nothing on it needs a dashboard view. Removing a route costs nothing to undo; deleting 5,000 lines does.

The CLI keeps `run`, `grade`, `report`, `gate`, `known`, `serve` and `mcp`. `gate` stays because running an eval in CI is how a team uses one. `compare`, pairwise grading and the ATIF trajectory files are candidates to drop: nothing in the loop reads them.

## Canvas questions still open

The canvas notes settle where a sketch is saved (`canvas.sift`, beside `eval.toml`), how a canvas starts (an existing eval, a template, or blank) and that the agent translates the sketch in place. Three questions remain. Proposed answers:

### What the MCP server offers for the canvas

- `read_eval` also returns the eval's `canvas.sift`: its cards, their rough text, the links and, for each card that became real, the file it became. No new tool.
- `propose_change` takes an optional list of card ids that the proposal answers. That list is how the canvas numbers each card by its proposal.
- The agent never writes `canvas.sift`. A card's state follows from what sift already knows: proposed while an open proposal names it, in the eval once the file it names exists.

### Where a proposal is accepted

On both the canvas and the proposal page, through the same action and the same server route. The right-click wheel on a numbered card shows the proposal's machine checks (the do-nothing run fails, known runs hold, how many saved verdicts change) beside Accept. The proposal page stays the place for the diff and for comments.

### How observations reach the canvas

Each card of a real stage carries one line of what the trials showed: how many trials a check fails, the worst task, the best config, the verdict's pass count. A click on that line opens Observations filtered to that stage. A check that has never failed is marked in amber, because it may be a blind spot.
