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
  it("converts from dollars and puts the symbol first", () => {
    expect(formatCost(0.5, { symbol: "₹", rate: 90 })).toBe("₹45.00")
  })

  it("keeps two significant digits under one unit, and two decimals from there", () => {
    const inDollars = (usd: number) => formatCost(usd, { symbol: "$", rate: 1 })
    expect(
      [0, 0.0031, 0.01303, 0.0138, 0.2, 0.254, 0.994, 0.995, 1, 12.345].map(
        inDollars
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
