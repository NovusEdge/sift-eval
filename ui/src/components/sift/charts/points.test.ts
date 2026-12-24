import { describe, expect, it } from "vitest"

import { bridgeGaps, pointAfterKey } from "./points"

describe("bridgeGaps", () => {
  it("draws a line across a gap and leaves the ends unknown", () => {
    const values = [null, 2, null, null, 8, null]
    expect(bridgeGaps(values)).toEqual([null, 2, 4, 6, 8, null])
  })
})

describe("pointAfterKey", () => {
  const batchOf = (...configs: string[]) => ({
    batchId: "b",
    startedAt: "2024-01-01T00:00:00Z",
    configs: Object.fromEntries(
      configs.map((config) => [config, { rate: 0.5, trials: 1 }])
    ),
  })
  const points = [batchOf("a", "c"), batchOf("a"), batchOf("c"), batchOf("a")]
  const press = (config: string, index: number, key: string) =>
    pointAfterKey(points, ["a", "never-ran", "c"], { config, index }, key)

  it("steps over a batch the config is missing from", () => {
    expect(press("a", 1, "ArrowRight")).toEqual({ config: "a", index: 3 })
    expect(press("a", 3, "ArrowLeft")).toEqual({ config: "a", index: 1 })
  })

  it("moves to the nearest batch of the next config that has any", () => {
    expect(press("a", 3, "ArrowDown")).toEqual({ config: "c", index: 2 })
    expect(press("c", 2, "ArrowUp")).toEqual({ config: "a", index: 1 })
  })

  it("stays put at an edge", () => {
    expect(press("a", 3, "ArrowRight")).toBeNull()
    expect(press("a", 0, "ArrowUp")).toBeNull()
  })
})
