import { describe, expect, it } from "vitest"

import { nextCell } from "./gridKeys"

const at = (offsetLeft: number, offsetTop: number) => ({
  offsetLeft,
  offsetTop,
})
// Two groups of three columns: the first ends after one cell of its second row.
const CELLS = [
  at(0, 0),
  at(100, 0),
  at(200, 0),
  at(0, 40),
  at(0, 120),
  at(100, 120),
  at(0, 160),
  at(100, 160),
]

describe("nextCell", () => {
  it("moves down to the nearest column of the next row", () => {
    expect(nextCell(CELLS, 2, "ArrowDown")).toBe(3)
    expect(nextCell(CELLS, 3, "ArrowDown")).toBe(4)
    expect(nextCell(CELLS, 5, "ArrowUp")).toBe(3)
    expect(nextCell(CELLS, 5, "ArrowDown")).toBe(7)
  })

  it("stops at the edges", () => {
    expect(nextCell(CELLS, 0, "ArrowLeft")).toBeNull()
    expect(nextCell(CELLS, 1, "ArrowUp")).toBeNull()
    expect(nextCell(CELLS, 7, "ArrowDown")).toBeNull()
  })
})
