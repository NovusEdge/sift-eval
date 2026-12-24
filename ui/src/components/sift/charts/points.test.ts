import { describe, expect, it } from "vitest"

import { bridgeGaps, labelStep, pointAfterKey, startLabels } from "./points"

describe("startLabels", () => {
  const labelsOf = (...starts: string[]) =>
    startLabels(starts.map((startedAt) => ({ startedAt })))

  it("adds the time only to batches of one day", () => {
    expect(
      labelsOf(
        "2026-12-04T09:15:00Z",
        "2026-12-24T02:17:08Z",
        "2026-12-24T02:19:16Z"
      )
    ).toEqual(["Dec 4", "Dec 24, 02:17 UTC", "Dec 24, 02:19 UTC"])
  })

  it("adds the seconds only to batches of one minute", () => {
    expect(
      labelsOf(
        "2026-12-24T02:17:08Z",
        "2026-12-24T02:17:24Z",
        "2026-12-24T02:18:57Z"
      )
    ).toEqual([
      "Dec 24, 02:17:08 UTC",
      "Dec 24, 02:17:24 UTC",
      "Dec 24, 02:18 UTC",
    ])
  })
})

describe("labelStep", () => {
  it("labels every batch while the labels fit, and skips evenly when they do not", () => {
    // Six batches over 750px stand 150px apart, and labels keep 12px between them.
    expect(labelStep(6, 750, 138)).toBe(1)
    expect(labelStep(6, 750, 139)).toBe(2)
    expect(labelStep(6, 500, 144)).toBe(2)
    expect(labelStep(6, 250, 144)).toBe(4)
  })

  it("draws no more than eight labels, however wide the chart", () => {
    expect(labelStep(8, 5000, 44)).toBe(1)
    expect(labelStep(9, 5000, 44)).toBe(2)
    expect(labelStep(17, 5000, 44)).toBe(3)
  })

  it("labels a single batch", () => {
    expect(labelStep(1, 100, 144)).toBe(1)
  })
})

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
