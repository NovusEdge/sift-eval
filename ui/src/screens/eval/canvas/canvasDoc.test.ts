import { describe, expect, it } from "vitest"

import {
  addCard,
  addLink,
  EMPTY_CANVAS,
  moveCards,
  parseCanvas,
  removeCards,
  removeLinks,
  reverseLink,
  type SketchCard,
  updateCard,
  updateLink,
} from "./canvasDoc"

const card = (id: string, extra: Partial<SketchCard> = {}): SketchCard => ({
  id,
  kind: "task",
  title: id,
  text: "",
  x: 0,
  y: 0,
  pinned_to: null,
  ...extra,
})

describe("parseCanvas", () => {
  it("keeps a valid document", () => {
    const doc = {
      version: 1,
      cards: [card("c-1")],
      links: [{ id: "l-1", from: "c-1", to: "verdict", label: "" }],
    }
    expect(parseCanvas(doc)).toEqual(doc)
  })
  it("drops what it cannot read instead of failing", () => {
    expect(parseCanvas(null)).toEqual(EMPTY_CANVAS)
    expect(parseCanvas({ version: 7, cards: [], links: [] })).toEqual(
      EMPTY_CANVAS
    )
    const doc = parseCanvas({
      version: 1,
      cards: [
        card("c-1"),
        { id: "c-2", kind: "hexagon" },
        card("c-1"),
        card("c-3", { x: Number.NaN }),
      ],
      links: [
        { id: "l-1", from: "c-1", to: "c-gone", label: "" },
        { id: "l-2", from: "c-1", to: "run", label: "" },
      ],
    })
    expect(doc.cards.map(({ id }) => id)).toEqual(["c-1"])
    expect(doc.links.map(({ id }) => id)).toEqual(["l-2"])
  })
})

describe("what the server would refuse", () => {
  const note = card("c-2", { kind: "instruction", pinned_to: "c-1" })
  const doc = { version: 1 as const, cards: [card("c-1"), note], links: [] }

  it("is not added or edited in", () => {
    expect(addCard(doc, card("c-1"), "c-1").doc).toBe(doc)
    expect(addLink(doc, "c-1", "")).toBe(doc)
    expect(addLink(doc, "c-gone", "run")).toBe(doc)
    expect(
      updateCard(doc, "c-2", { kind: "task" }).cards[1].pinned_to
    ).toBeNull()
    expect(updateCard(doc, "c-2", { pinned_to: "c-gone" })).toBe(doc)
  })
  it("is dropped when parsed", () => {
    const parsed = parseCanvas({
      version: 1,
      cards: [
        card("c-1", { pinned_to: "run" }),
        card("c-2", { kind: "instruction", pinned_to: "c-gone" }),
        card("c-3", { kind: "instruction", pinned_to: "run" }),
      ],
      links: [
        { id: "l-1", from: "c-1", to: "", label: "" },
        { id: "", from: "c-1", to: "run", label: "" },
      ],
    })
    expect(parsed.cards.map((each) => each.pinned_to)).toEqual([
      null,
      null,
      "run",
    ])
    expect(parsed.links).toEqual([])
  })
})

describe("editing", () => {
  it("adds, moves and changes a card", () => {
    const { doc, id } = addCard(
      EMPTY_CANVAS,
      { kind: "check", title: "", text: "", x: 4, y: 8, pinned_to: null },
      "c-a"
    )
    expect(id).toBe("c-a")
    const moved = moveCards(doc, { "c-a": { x: 10, y: 20 } })
    expect(
      updateCard(moved, "c-a", { title: "no waiting" }).cards[0]
    ).toMatchObject({ x: 10, y: 20, title: "no waiting" })
  })
  it("removeCard drops its links and frees its stickies", () => {
    const doc = {
      version: 1 as const,
      cards: [
        card("c-1"),
        card("c-2", { kind: "instruction", pinned_to: "c-1", x: 5, y: 6 }),
      ],
      links: [{ id: "l-1", from: "c-1", to: "run", label: "" }],
    }
    const after = removeCards(doc, ["c-1"])
    expect(after.cards).toEqual([
      card("c-2", { kind: "instruction", pinned_to: null, x: 5, y: 6 }),
    ])
    expect(after.links).toEqual([])
  })
  it("links once, and reverses", () => {
    const doc = addLink(
      addLink(
        { version: 1, cards: [card("c-1")], links: [] },
        "c-1",
        "run",
        "l-1"
      ),
      "c-1",
      "run",
      "l-2"
    )
    expect(doc.links).toHaveLength(1)
    expect(reverseLink(doc, "l-1").links[0]).toMatchObject({
      from: "run",
      to: "c-1",
    })
  })
  it("returns the same document when nothing changes", () => {
    expect(removeCards(EMPTY_CANVAS, ["c-x"])).toBe(EMPTY_CANVAS)
    const doc = addLink(
      { version: 1, cards: [card("c-1")], links: [] },
      "c-1",
      "run",
      "l-1"
    )
    expect(updateCard(doc, "c-1", { title: "c-1" })).toBe(doc)
    expect(moveCards(doc, { "c-1": { x: 0, y: 0 } })).toBe(doc)
    expect(addLink(doc, "run", "run")).toBe(doc)
    expect(updateLink(doc, "l-1", { label: "" })).toBe(doc)
    expect(reverseLink(doc, "l-x")).toBe(doc)
    expect(removeLinks(doc, ["l-x"])).toBe(doc)
  })
})
