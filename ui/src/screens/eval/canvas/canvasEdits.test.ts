import { describe, expect, it } from "vitest"

import type { CanvasDoc, SketchCard } from "./canvasDoc"
import {
  copyCards,
  freePlace,
  linkContext,
  linksOf,
  nodeContext,
  pasteCards,
  presentSelection,
  removeThings,
  tidyCards,
} from "./canvasEdits"

const card = (id: string, changes: Partial<SketchCard> = {}): SketchCard => ({
  id,
  kind: "task",
  title: id,
  text: "",
  x: 0,
  y: 0,
  pinned_to: null,
  ...changes,
})

const doc: CanvasDoc = {
  version: 1,
  cards: [
    card("c-a", { x: 100, y: 50 }),
    card("c-note", { kind: "instruction", x: 400, pinned_to: "c-a" }),
    card("c-b", { x: 10, y: 300 }),
  ],
  links: [
    { id: "l-in", from: "c-a", to: "c-note", label: "why" },
    { id: "l-out", from: "c-a", to: "c-b", label: "" },
    { id: "l-stage", from: "tasks", to: "run", label: "" },
  ],
}

it("lists a card's links by the name of their other end", () => {
  const fromCheck = { id: "l-check", from: "check guard", to: "c-a", label: "" }
  const linked = { ...doc, links: [...doc.links, fromCheck] }
  expect(linksOf(linked, "c-a")).toEqual({
    linksIn: [{ linkId: "l-check", name: "guard" }],
    linksOut: [
      { linkId: "l-in", name: "c-note" },
      { linkId: "l-out", name: "c-b" },
    ],
  })
})

it("keeps other cards' links and pins on a stage that was selected", () => {
  const onStage = {
    ...doc,
    cards: [
      ...doc.cards,
      card("c-pin", { kind: "instruction", pinned_to: "tasks" }),
    ],
    links: [{ id: "l-b", from: "c-b", to: "tasks", label: "" }],
  }
  const next = removeThings(onStage, ["c-a", "tasks"])
  expect(next.links).toEqual(onStage.links)
  expect(next.cards.at(-1)).toMatchObject({ id: "c-pin", pinned_to: "tasks" })
})

describe("copy and paste", () => {
  const clip = copyCards(doc, ["c-a", "c-note", "tasks"])

  it("takes the cards and only the links between them", () => {
    expect(clip.cards.map(({ id }) => id)).toEqual(["c-a", "c-note"])
    expect(clip.links.map(({ id }) => id)).toEqual(["l-in"])
  })

  it("pastes under new ids, with the link and the pin on the copies", () => {
    const { doc: next, ids } = pasteCards(doc, clip, { x: 24, y: 24 })
    const [a, note] = ids.map((id) => next.cards.find((one) => one.id === id)!)
    expect(ids).not.toContain("c-a")
    expect(a).toMatchObject({ title: "c-a", x: 124, y: 74 })
    expect(note.pinned_to).toBe(a.id)
    expect(next.links.at(-1)).toMatchObject({
      from: a.id,
      to: note.id,
      label: "why",
    })
    expect(next.links).toHaveLength(doc.links.length + 1)
  })

  it("keeps a pin to a stage, and drops one to a card that is gone", () => {
    const pins = {
      cards: [
        card("c-1", { kind: "instruction", pinned_to: "run" }),
        card("c-2", { kind: "instruction", pinned_to: "c-gone" }),
      ],
      links: [],
    }
    const { doc: next } = pasteCards(doc, pins, { x: 0, y: 0 })
    expect(next.cards.slice(-2).map((one) => one.pinned_to)).toEqual([
      "run",
      null,
    ])
  })
})

describe("tidyCards", () => {
  it("lays the cards in two rows, left to right, from their top left", () => {
    const next = tidyCards(doc, ["c-a", "c-note", "c-b"])
    const places = Object.fromEntries(
      next.cards.map(({ id, x, y }) => [id, [x, y]])
    )
    expect(places).toEqual({
      "c-b": [10, 0],
      "c-a": [10, 264],
      "c-note": [274, 0],
    })
  })

  it("leaves the document alone with no cards to move", () => {
    expect(tidyCards(doc, ["tasks"])).toBe(doc)
  })
})

it("moves a new card past everything stacked where it was to go", () => {
  const size = { width: 100, height: 40 }
  const stage = { left: 0, right: 100, top: -50, bottom: 50 }
  const below = { left: 0, right: 100, top: 90, bottom: 150 }
  const aside = { left: 500, right: 600, top: -500, bottom: 500 }
  expect(freePlace({ x: 0, y: 10 }, size, [stage, below, aside])).toEqual({
    x: 0,
    y: -94,
  })
  expect(freePlace({ x: 300, y: 10 }, size, [stage, below, aside])).toEqual({
    x: 300,
    y: 10,
  })
})

// A deleted id left in the selection stops Enter and names a gone link as a stage.
it("forgets a selected card or link once it is gone, and keeps stages", () => {
  const selected = new Set(["c-a", "c-gone", "l-in", "l-gone", "tasks"])
  expect([...presentSelection(doc, selected, ["tasks", "run"])]).toEqual([
    "c-a",
    "l-in",
    "tasks",
  ])
})

describe("what is under the pointer", () => {
  const none = new Set<string>()

  it("tells cards, notes and stages apart", () => {
    expect(nodeContext(doc, none, "c-a")).toEqual({
      on: "rough card",
      cardId: "c-a",
    })
    expect(nodeContext(doc, none, "c-note")).toMatchObject({ on: "sticky" })
    expect(nodeContext(doc, none, "verdict")).toMatchObject({ isFixed: true })
    expect(nodeContext(doc, none, "tasks")).toMatchObject({ isFixed: false })
    expect(nodeContext(doc, none, "c-gone")).toBeNull()
  })

  it("is the selection only when the target is one of several", () => {
    const selected = new Set(["c-a", "tasks", "l-in", "c-gone"])
    expect(nodeContext(doc, selected, "c-a")).toEqual({
      on: "selection",
      ids: ["c-a", "tasks"],
    })
    expect(nodeContext(doc, selected, "c-b")).toMatchObject({
      on: "rough card",
    })
    expect(nodeContext(doc, new Set(["c-a", "l-in"]), "c-a")).toMatchObject({
      on: "rough card",
    })
  })

  it("keeps the eval's own lines from being edited", () => {
    expect(linkContext(doc, "l-in")).toMatchObject({ isEvalOrder: false })
    expect(linkContext(doc, "l-stage")).toMatchObject({ isEvalOrder: false })
    expect(linkContext(doc, "tasks run")).toMatchObject({ isEvalOrder: true })
  })
})
