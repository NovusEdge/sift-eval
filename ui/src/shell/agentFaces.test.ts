import { describe, expect, it } from "vitest"

import { facesOf, recipientOf } from "./connectedAgents"

describe("recipientOf", () => {
  const [claude, codex] = [{ id: "claude" }, { id: "codex" }]

  it("falls back once the chosen agent has disconnected", () => {
    const both = [claude, codex]
    expect(recipientOf(both, "codex", "claude")).toBe(codex)
    expect(recipientOf(both, "gone", "claude")).toBe(claude)
    expect(recipientOf(both, "gone", "gone too")).toBeNull()
    expect(recipientOf([codex], "gone")).toBe(codex)
  })
})

describe("facesOf", () => {
  it("shows up to three agents, and counts past two for more", () => {
    expect(facesOf(["a", "b", "c"])).toEqual({
      faces: ["a", "b", "c"],
      more: 0,
    })
    expect(facesOf(["a", "b", "c", "d", "e"])).toEqual({
      faces: ["a", "b"],
      more: 3,
    })
  })
})
