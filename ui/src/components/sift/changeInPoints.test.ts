import { describe, expect, it } from "vitest"

import { changeInPoints } from "./changeInPoints"

describe("changeInPoints", () => {
  it("is the difference of the two percentages as they are printed", () => {
    // 33% to 67%, although the rates are 33.3 points apart.
    expect(changeInPoints(2 / 3, 1 / 3)).toBe(34)
    expect(changeInPoints(1 / 3, 2 / 3)).toBe(-34)
    expect(changeInPoints(0.4375, 0.5625)).toBe(-12)
  })

  it("is 0 where both print the same percentage", () => {
    expect(changeInPoints(0.6046, 0.5954)).toBe(0)
  })
})
