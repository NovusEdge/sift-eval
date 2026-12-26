import { expect, it } from "vitest"

import { drawableLinks, sketchNodes } from "./sketchNodes"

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

it("leaves out links to stages the eval no longer has", () => {
  expect(
    drawableLinks(doc, new Set(["check guard"])).map(({ id }) => id)
  ).toEqual(["l-1"])
})
