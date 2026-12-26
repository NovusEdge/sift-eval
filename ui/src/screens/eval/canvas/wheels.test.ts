import { describe, expect, it } from "vitest"

import { type WheelContext, wheelFor } from "./wheels"

const contexts: WheelContext[] = [
  { on: "pane", canPaste: false },
  { on: "rough card", cardId: "c-1" },
  { on: "stage", stageId: "check guard", isFixed: false },
  { on: "sticky", cardId: "c-2" },
  { on: "link", linkId: "l-1", isEvalOrder: false },
  { on: "selection", ids: ["c-1", "c-2"] },
]

const dimmed = (context: WheelContext) =>
  wheelFor(context)
    .filter(({ isDisabled }) => isDisabled)
    .map(({ label }) => label)

describe("wheelFor", () => {
  it("never puts two items in one slot", () => {
    for (const context of contexts) {
      const slots = wheelFor(context).map(({ slot }) => slot)
      expect(new Set(slots).size).toBe(slots.length)
    }
  })
  it("keeps the fixed slots fixed wherever they apply", () => {
    const at = (context: WheelContext, slot: string) =>
      wheelFor(context).find((item) => item.slot === slot)?.label
    for (const context of contexts.slice(1)) {
      if (at(context, "S")) expect(at(context, "S")).toBe("Delete")
      if (at(context, "NE")) expect(at(context, "NE")).toBe("Ask")
    }
    for (const context of [contexts[1], contexts[2], contexts[4], contexts[5]])
      expect(at(context, "W")).toBe("Instruction")
    expect(at(contexts[0], "W")).toBe("Instruction")
  })
  it("dims what cannot be done instead of leaving a gap", () => {
    expect(
      wheelFor({ on: "pane", canPaste: false }).find(({ slot }) => slot === "S")
    ).toMatchObject({ label: "Paste", isDisabled: true })
    expect(dimmed({ on: "link", linkId: "l-1", isEvalOrder: true })).toEqual([
      "Label",
      "Reverse",
      "Delete",
    ])
    expect(dimmed({ on: "stage", stageId: "run", isFixed: true })).toEqual([
      "Link",
    ])
  })
  it("gives every item a one-word label and a sentence", () => {
    for (const item of contexts.flatMap(wheelFor)) {
      expect(item.label).toMatch(/^\S+$/)
      expect(item.sentence.length).toBeGreaterThan(item.label.length)
    }
  })
})
