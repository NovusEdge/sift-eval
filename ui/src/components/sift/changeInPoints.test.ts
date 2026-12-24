import { describe, expect, it } from "vitest"

import { changeInPoints } from "./changeInPoints"

describe("changeInPoints", () => {
  it("is 0 for anything under half a point", () => {
    expect(changeInPoints(0.6046, 0.6)).toBe(0)
    expect(changeInPoints(0.5954, 0.6)).toBe(0)
  })

  it("counts exactly half a point, whatever the fractions round to", () => {
    expect(changeInPoints(0.605, 0.6)).toBe(1)
    expect(changeInPoints(0.805, 0.8)).toBe(1)
    expect(changeInPoints(0.695, 0.7)).toBe(-1)
  })

  it("rounds larger changes to whole points and keeps the direction", () => {
    expect(changeInPoints(0.73, 0.69)).toBe(4)
    expect(changeInPoints(0.4375, 0.5625)).toBe(-13)
  })
})
