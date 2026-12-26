# Canvas primitives an agent can edit

The canvas is a fixed set of primitives: card kinds, links between cards and stages, and a small set of edit operations. The UI and an agent work from the same set. The agent reads the canvas as data and changes it with the operations, the way a person does with the mouse. This follows the idea behind [OpenUI](https://github.com/thesysdev/openui): the app owns the library, and the agent only combines what is in it. sift does not use OpenUI itself, because OpenUI streams fresh UI into a chat reply, and the canvas is a saved document that a person and an agent edit over days.

This builds on [canvas-spec.md](canvas-spec.md), part 2, and lands after it. Nothing here is built yet.

## What exists today

- `canvas.sift`, version 1: cards `{id, kind, title, text, x, y, pinned_to}` and links `{id, from, to, label}`. `canvas_file.py` checks it; the UI writes it through `PUT /api/evals/{name}/canvas` with If-Match.
- Twelve card kinds, listed twice: `CARD_KINDS` in `canvas_file.py` and in `canvasDoc.ts`. Labels and icons are only in `cardKinds.ts`.
- A link end that does not start with `c-` names a stage. Only the UI knows the stage ids: `tasks`, `configs`, `run`, `check <name>`, `verdict`. The server accepts any such string.
- `read_eval` returns the canvas. After part 2, each card carries `state` and `proposal`.
- `GET /api/events` tells an open page which kinds changed (`agents`, `proposals`, `batches`, `trials`). The canvas does not listen: it learns of an outside change only on its next save, through the 412 reload and rebase.

## Design

### 1. One list of primitives

`canvas_file.py` holds the one table of card kinds: for each, its id, label and a one-line meaning ("check: a rule every trial is graded against"). From it:

- `api_models.py` types `kind` as a `Literal` of the ids, so `api.generated.ts` gives the UI its `CardKind`, and `canvasDoc.ts` stops listing kinds. `KIND_OF` in `cardKinds.ts` keeps the icons, typed `Record<CardKind, …>`, so a kind added on the server fails tsc until it has an icon.
- The `edit_canvas` tool description and `guide.md` list each kind with its meaning, written from the table at start-up.

### 2. Who wrote a card

`canvas.sift` goes to version 2. A card gains `author`: `"person"` or the agent's name as `sift connect` knows it.

- The server reads version 1 as version 2 with every card `author: "person"`, and writes version 2.
- The UI marks an agent's card with the agent's colour and name, as on its presence frame.
- A person's edit to an agent's card makes it `"person"`. From then on it is the person's.

### 3. Stages the server knows

`read_eval` lists the eval's stages with their ids, as the UI names them: `tasks`, `configs`, `run`, one `check <name>` per check in grader order, and `verdict`. `check_canvas` still accepts a stage id the eval no longer has, so a removed check does not make the file invalid. Part 2 uses the same list for "From your cards".

### 4. `edit_canvas`

A new MCP tool and a route behind it, `POST /api/evals/{name}/canvas/edits`. It takes:

- `etag`: the canvas version the agent last read, from `read_eval`;
- `edits`: a list of operations, applied in order.

| Operation | Fields | Mirrors in `canvasDoc.ts` |
|---|---|---|
| `add_card` | `kind`, `title`, `text`, `x`, `y`, `pinned_to` | `addCard` |
| `update_card` | `id`, any of `title`, `text`, `kind`, `pinned_to` | `updateCard` |
| `move_cards` | `ids`, `dx`, `dy` | `moveCards` |
| `remove_cards` | `ids` | `removeCards` |
| `add_link` | `from`, `to`, `label` | `addLink` |
| `update_link` | `id`, `label` | `updateLink` |
| `reverse_link` | `id` | `reverseLink` |
| `remove_links` | `ids` | `removeLinks` |

The server makes new ids. It applies every edit to a copy, runs `check_canvas` on the result, and writes it only if the ETag still matches. It is all or nothing: one refused edit writes nothing, and the answer names the edit by index and says why. A success returns the new canvas, its ETag and the ids it made.

On a stale ETag the tool refuses with the current canvas, and the agent applies its edits again to that.

### 5. What the agent may change

| Target | Add | Move | Change words or kind | Remove |
|---|---|---|---|---|
| Its own card, no proposal names it | yes | yes | yes | yes |
| A person's card | | yes | no | no |
| A card any proposal names, or a folded card | | no | no | no |
| A link | yes, to any card or stage | | label, own links only | own links only |

A link gains `author` like a card. The agent's version of a person's card goes in a proposal, never over the person's words: part 2 keeps those word for word. Pinning an instruction counts as changing it.

### 6. An open canvas sees the change

`/api/events` gains the kind `canvas`, keyed on the eval's `canvas.sift` ETag. `useCanvasFile` subscribes, reads the canvas again, and rebases its unsaved edits on it with `rebaseCanvas`, as the 412 path does. An agent's edit shows on an open canvas without a save, and the person's typing is kept.

The canvas has no undo today, so each agent edit carries its own. `edit_canvas` returns, beside the new canvas, the inverse edits (a removal for each card it added, the old words for each it changed, the opposite move). The status line under the canvas, where the save error and the unsaved notice show today, reads "demo-agent changed 3 cards · Undo · Dismiss". The rail does not change.

- Undo applies the inverse edits through `change()`, like any edit, so it saves and rebases as usual.
- Only the newest batch can be undone. The offer goes when the person edits anything the batch touched, or when the next agent batch arrives.
- An inverse edit whose target changed since the batch (from another tab, or arriving through a rebase) is skipped, and the line says so: "Undid 2 of 3: you changed one since". Undo never overwrites the person's later work.

## Errors

| Case | Behaviour |
|---|---|
| Stale ETag | Refused with the current canvas and ETag; nothing written |
| An edit breaks a rule of section 5 | Refused, naming the edit's index, the card and the rule |
| An unknown card, link or stage id | Refused, naming the id |
| The result fails `check_canvas` (too many cards, text too long) | Refused with `check_canvas`'s message |
| A sample eval | Refused, as every edit there is |
| `canvas.sift` is broken | Refused, saying the file is broken. Part 2's `canvas_error` tells the agent the same in `read_eval` |

## Tests

Server, against the same cases as the UI functions, so a canvas the server writes never fails the UI's `parseCanvas`:

- `add_card` with an id the canvas already has is ignored (the server makes ids, so this covers a pasted id).
- `add_link` with an empty end, or a `c-` end not on the canvas, is ignored.
- `update_card` clears `pinned_to` on a card that is not an instruction, and refuses a pin to a missing card.
- `remove_cards` drops the card's links and unpins notes pinned to it; a stage id in `ids` strips none of the stage's links.
- A version 1 file with a dangling link and a missing pin reads with the link dropped and the pin cleared.
- Every row of the section 5 table, allowed and refused, including a person's card named by a proposal.
- A batch with one refused edit writes nothing.
- A stale ETag writes nothing and returns the current canvas.
- Applying a batch and then its inverse edits gives back the canvas before it, for every operation.
- `edit_canvas`'s result passes the UI's `parseCanvas` unchanged (a fixture shared by pytest and vitest).

UI:

- Undo after the person changed one of the batch's cards in another tab skips that card and reports "Undid 2 of 3"; an edit in this tab to a touched card drops the offer.
- On a `canvas` event, a canvas with unsaved edits keeps them: an item one side changed and the other removed is kept, as `rebaseItems` does.
- Browser: an agent's edit (stand-in `demo-agent`, no model) appears while the person types in another card, and the notice's Undo takes it back.

## Out of scope

- Agents rearranging the Observations cards. The same pattern would serve it: a fixed list of cards with operations. Its own spec.
- Layout by the server. The agent gives `x` and `y`; the UI does not move cards for it.
