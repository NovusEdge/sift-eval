import {
  addCard,
  addLink,
  type CanvasDoc,
  type CardKind,
  isCardId,
  moveCards,
  newCardId,
  newLinkId,
  type SketchCard,
  type SketchLink,
  updateCard,
  updateLink,
} from "./canvasDoc"
import { KIND_OF } from "./cardKinds"
import type { WheelContext } from "./wheels"

/** The key that adds a card of a kind. */
export const KIND_KEY: Partial<Record<CardKind, string>> = {
  task: "T",
  check: "C",
  judge: "J",
  branch: "B",
  dataset: "D",
  instruction: "I",
  intent: "Q",
}

export type Clip = { cards: SketchCard[]; links: SketchLink[] }

/** The cards among `ids`, and the links that run between two of them. */
export function copyCards(doc: CanvasDoc, ids: readonly string[]): Clip {
  const cards = doc.cards.filter(({ id }) => ids.includes(id))
  const copied = new Set(cards.map(({ id }) => id))
  const links = doc.links.filter(
    ({ from, to }) => copied.has(from) && copied.has(to)
  )
  return { cards, links }
}

/** Adds the clip under new ids, moved by `offset`; `ids` are the new cards'. */
export function pasteCards(
  doc: CanvasDoc,
  clip: Clip,
  offset: { x: number; y: number }
): { doc: CanvasDoc; ids: string[] } {
  const newIds = new Map(clip.cards.map(({ id }) => [id, newCardId()]))
  const renamed = (id: string) => newIds.get(id) ?? id
  let next = doc
  for (const card of clip.cards) {
    const place = { x: card.x + offset.x, y: card.y + offset.y }
    const copy = { ...card, ...place, pinned_to: null }
    next = addCard(next, copy, renamed(card.id)).doc
  }
  // Pins after all the cards are in: a note may be pinned to a later one.
  for (const card of clip.cards) {
    if (card.pinned_to === null) continue
    const pinned_to = renamed(card.pinned_to)
    next = updateCard(next, renamed(card.id), { pinned_to })
  }
  for (const link of clip.links) {
    const id = newLinkId()
    next = addLink(next, renamed(link.from), renamed(link.to), id)
    next = updateLink(next, id, { label: link.label })
  }
  return { doc: next, ids: [...newIds.values()] }
}

/** Where the top left card of a clip or selection is. */
export const topLeft = (cards: readonly { x: number; y: number }[]) => ({
  x: Math.min(...cards.map(({ x }) => x)),
  y: Math.min(...cards.map(({ y }) => y)),
})

const TIDY_ROWS = 2
const TIDY_STEP = 264

export function tidyCards(doc: CanvasDoc, ids: readonly string[]): CanvasDoc {
  const cards = doc.cards.filter(({ id }) => ids.includes(id))
  if (cards.length === 0) return doc
  const start = topLeft(cards)
  // Down each column in turn, so the left-to-right order survives.
  const places = [...cards]
    .sort((one, other) => one.x - other.x || one.y - other.y)
    .map(({ id }, index) => [
      id,
      {
        x: start.x + Math.floor(index / TIDY_ROWS) * TIDY_STEP,
        y: start.y + (index % TIDY_ROWS) * TIDY_STEP,
      },
    ])
  return moveCards(doc, Object.fromEntries(places))
}

/** A note pinned to a thing: right of and above its top right corner. */
export const pinnedPlace = (topRight: { x: number; y: number }) => ({
  x: topRight.x + 40,
  y: topRight.y - 40,
})

const STAGE_TITLES: Record<string, string> = {
  tasks: "Tasks",
  configs: "Configs",
  run: "Agent run",
  verdict: "Verdict",
}

export const stageTitle = (stageId: string) =>
  STAGE_TITLES[stageId] ?? stageId.replace(/^check /, "")

/** What a card or stage is called where another one names it. */
export function thingName(doc: CanvasDoc, id: string): string {
  if (!isCardId(id)) return stageTitle(id)
  const card = doc.cards.find((one) => one.id === id)
  if (!card) return id
  return card.title || card.text || KIND_OF[card.kind].label
}

export function linksOf(doc: CanvasDoc, id: string) {
  const named = (linkId: string, end: string) => ({
    linkId,
    name: thingName(doc, end),
  })
  return {
    linksIn: doc.links
      .filter((link) => link.to === id)
      .map((link) => named(link.id, link.from)),
    linksOut: doc.links
      .filter((link) => link.from === id)
      .map((link) => named(link.id, link.to)),
  }
}

/**
 * The selected ids that are still there. A controlled React Flow reports no deselect for an
 * element that leaves its props, and a reload after a conflict can drop one too.
 */
export function presentSelection(
  doc: CanvasDoc | null,
  selected: ReadonlySet<string>,
  stageIds: readonly string[]
): ReadonlySet<string> {
  const present = new Set([
    ...stageIds,
    ...(doc ? [...doc.cards, ...doc.links].map(({ id }) => id) : []),
  ])
  return new Set([...selected].filter((id) => present.has(id)))
}

/** The selected cards and stages: no links, and no card that has been removed. */
export function selectedNodes(
  doc: CanvasDoc | null,
  selected: ReadonlySet<string>
): string[] {
  const linkIds = new Set(doc?.links.map(({ id }) => id))
  const cardIds = new Set(doc?.cards.map(({ id }) => id))
  return [...selected].filter((id) =>
    isCardId(id) ? cardIds.has(id) : !linkIds.has(id)
  )
}

/** Null for a card that is no longer there. */
export function nodeContext(
  doc: CanvasDoc | null,
  selected: ReadonlySet<string>,
  id: string
): WheelContext | null {
  const picked = selectedNodes(doc, selected)
  if (picked.length > 1 && picked.includes(id)) {
    return { on: "selection", ids: picked }
  }
  if (!isCardId(id)) {
    const isFixed = id === "run" || id === "verdict"
    return { on: "stage", stageId: id, isFixed }
  }
  const card = doc?.cards.find((one) => one.id === id)
  if (!card) return null
  return card.kind === "instruction"
    ? { on: "sticky", cardId: id }
    : { on: "rough card", cardId: id }
}

/** A line the canvas draws for the eval itself is not in the document. */
export function linkContext(
  doc: CanvasDoc | null,
  linkId: string
): WheelContext {
  const isEvalOrder = !doc?.links.some(({ id }) => id === linkId)
  return { on: "link", linkId, isEvalOrder }
}
