import { describe, expect, it } from "vitest"

import { facesOf } from "./connectedAgents"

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
