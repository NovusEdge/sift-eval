import { describe, expect, it } from "vitest"

import { bridgeGaps, pointsInRange } from "./points"

const pointAt = (startedAt: string) => ({
  batchId: startedAt,
  startedAt,
  configs: {},
})

describe("pointsInRange", () => {
  const points = [
    pointAt("2024-01-01T00:00:00Z"),
    pointAt("2024-02-20T00:00:00Z"),
    pointAt("2024-02-27T00:00:00Z"),
  ]

  it("counts back from the newest point, however old it is", () => {
    expect(pointsInRange(points, 7)).toEqual(points.slice(1))
  })

  it("keeps every point when there is no limit", () => {
    expect(pointsInRange(points, null)).toEqual(points)
  })

  it("accepts an eval with no runs", () => {
    expect(pointsInRange([], 7)).toEqual([])
  })
})

describe("bridgeGaps", () => {
  it("draws a line across a gap and leaves the ends unknown", () => {
    const values = [null, 2, null, null, 8, null]
    expect(bridgeGaps(values)).toEqual([null, 2, 4, 6, 8, null])
  })
})
