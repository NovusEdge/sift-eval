import { describe, expect, it } from "vitest"

import { averageCost, formatCost, totalCost } from "./cost"
import { testTrial } from "./testTrial"

describe("totalCost", () => {
  it("says how many trials the sum covers", () => {
    const trials = [0.2, null, 0.4].map((cost_usd) => testTrial({ cost_usd }))
    expect(totalCost(trials)?.recordedTrials).toBe(2)
    expect(totalCost(trials)?.usd).toBeCloseTo(0.6, 10)
  })

  it("is null, not zero, when no trial has a cost", () => {
    expect(totalCost([testTrial({ cost_usd: null })])).toBeNull()
  })
})

describe("averageCost", () => {
  it("leaves trials without a cost out of the mean", () => {
    const trials = [0.2, null, 0.4].map((cost_usd) => testTrial({ cost_usd }))
    expect(averageCost(trials)).toBeCloseTo(0.3, 10)
  })

  it("is null when no trial has a cost", () => {
    expect(averageCost([testTrial({ cost_usd: null })])).toBeNull()
  })
})

describe("formatCost", () => {
  it("keeps two significant digits under one dollar, and two decimals from there", () => {
    expect(
      [0, 0.0031, 0.01303, 0.0138, 0.2, 0.254, 0.994, 0.995, 1, 12.345].map(
        formatCost
      )
    ).toEqual([
      "$0.00",
      "$0.0031",
      "$0.013",
      "$0.014",
      "$0.20",
      "$0.25",
      "$0.99",
      "$1.00",
      "$1.00",
      "$12.35",
    ])
  })
})
