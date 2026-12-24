import { describe, expect, it } from "vitest"

import { averageCost, formatCost } from "./cost"
import { testTrial } from "./testTrial"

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

  it("does not round a small cost down to nothing", () => {
    expect(formatCost(0.0031, { symbol: "$", rate: 1 })).toBe("$0.0031")
    expect(formatCost(0, { symbol: "$", rate: 1 })).toBe("$0.00")
  })
})
