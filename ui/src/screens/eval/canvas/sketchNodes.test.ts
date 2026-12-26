import { expect, it } from "vitest"

import { drawableLinks, sketchEdges, sketchNodes } from "./sketchNodes"

const doc = {
  version: 1 as const,
  cards: [
    {
      id: "c-1",
      kind: "task" as const,
      title: "t",
      text: "",
      x: 1,
      y: 2,
      pinned_to: null,
    },
  ],
  links: [
    { id: "l-1", from: "c-1", to: "check guard", label: "" },
    { id: "l-2", from: "c-1", to: "check gone", label: "" },
  ],
}

it("places each card where the file says, and marks the selected one", () => {
  expect(sketchNodes(doc, new Set(["c-1"]))[0]).toMatchObject({
    id: "c-1",
    position: { x: 1, y: 2 },
    data: { isSelected: true },
  })
})

const note = {
  id: "c-2",
  kind: "instruction" as const,
  title: "",
  text: "stricter",
  x: 0,
  y: 0,
  pinned_to: "c-1",
}

it("draws a pinned sticky's line to what it is pinned to", () => {
  const pinned = { ...doc, cards: [...doc.cards, note] }
  const edge = sketchEdges(pinned).find(({ id }) => id === "pin c-2")
  expect(edge).toMatchObject({
    source: "c-2",
    target: "c-1",
    // The line is not a link of the document, so Delete must not take it.
    deletable: false,
  })
  expect(edge?.markerEnd).toBeUndefined()
})

it("draws an instruction as a sticky", () => {
  const pinned = { ...doc, cards: [...doc.cards, note] }
  expect(sketchNodes(pinned, new Set()).map(({ type }) => type)).toEqual([
    "sketch",
    "sticky",
  ])
})

it("leaves out links to stages the eval no longer has", () => {
  expect(
    drawableLinks(doc, new Set(["check guard"])).map(({ id }) => id)
  ).toEqual(["l-1"])
})
