import { describe, expect, it } from "vitest"

import { arrange, type Arrangement, freePlace, type Placed } from "./arrange"

const MIN = { w: 3, h: 2 }

// Two tiles side by side, and a third under the first.
const TILES: Placed[] = [
  { id: "a", x: 0, y: 0, w: 6, h: 4 },
  { id: "b", x: 6, y: 0, w: 6, h: 6 },
  { id: "c", x: 0, y: 4, w: 6, h: 3 },
]

const after = (id: string, step: Arrangement, tiles = TILES) =>
  Object.fromEntries(
    arrange(tiles, id, step, MIN).map((tile) => [tile.id, tile])
  )

describe("arrange", () => {
  it("swaps a tile with the one above it, and back", () => {
    const up = arrange(TILES, "c", "up", MIN)
    expect(up).toEqual([
      { id: "a", x: 0, y: 3, w: 6, h: 4 },
      { id: "b", x: 6, y: 0, w: 6, h: 6 },
      { id: "c", x: 0, y: 0, w: 6, h: 3 },
    ])
    expect(arrange(up, "c", "down", MIN)).toEqual(TILES)
  })

  it("pushes a tile that is in the way down", () => {
    const { a, b } = after("a", "right")
    expect(a).toMatchObject({ x: 1, y: 0 })
    expect(b).toMatchObject({ x: 6, y: 4 })
  })

  it("closes the gap a shorter tile leaves", () => {
    expect(after("a", "shorter").c.y).toBe(3)
  })

  it("grows to the left at the right edge", () => {
    expect(after("b", "wider").b).toMatchObject({ x: 5, w: 7 })
  })

  it.each([
    ["a", "left"],
    ["a", "up"],
    ["b", "right"],
    ["c", "down"],
  ] as const)("returns the same tiles when %s cannot go %s", (id, step) => {
    expect(arrange(TILES, id, step, MIN)).toBe(TILES)
  })

  it("stops at the smallest size and at the full width", () => {
    const tiles = [{ id: "a", x: 0, y: 0, w: 3, h: 2 }]
    expect(arrange(tiles, "a", "narrower", MIN)).toBe(tiles)
    expect(arrange(tiles, "a", "shorter", MIN)).toBe(tiles)
    const full = [{ id: "a", x: 0, y: 0, w: 12, h: 2 }]
    expect(arrange(full, "a", "wider", MIN)).toBe(full)
  })
})

describe("freePlace", () => {
  it("goes as high as it can under the other tiles", () => {
    expect(freePlace(TILES, 6)).toEqual({ x: 6, y: 6 })
    expect(freePlace(TILES, 7)).toEqual({ x: 0, y: 7 })
    expect(freePlace([], 6)).toEqual({ x: 0, y: 0 })
  })

  it("passes over a gap that has a tile below it", () => {
    const below = { id: "d", x: 6, y: 9, w: 6, h: 2 }
    expect(freePlace([...TILES, below], 6)).toEqual({ x: 0, y: 7 })
  })
})
