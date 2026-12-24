import { describe, expect, it } from "vitest"

import { testTrial } from "./testTrial"
import { trustMark, trustReasons } from "./trust"

const threeTrials = [testTrial(), testTrial(), testTrial()]

function mark(
  low: number,
  high: number,
  comparedWith: number | null = null,
  trials = threeTrials
) {
  const range = { rate: low, low, high }
  return trustMark({ range, trials, threshold: 0.05, comparedWith })
}

describe("trustMark", () => {
  it("marks the rate only when the range is wider than the threshold", () => {
    // 0.75 - 0.7 is a little over 0.05 in floating point.
    expect(mark(0.7, 0.75)).toBeNull()
    expect(mark(0.7, 0.76)).toBe("rate")
  })

  it("marks the change instead when the range crosses the compared value", () => {
    expect(mark(0.6, 0.8, 0.7)).toBe("change")
    expect(mark(0.69, 0.71, 0.7)).toBe("change")
  })

  it("does not mark the change when the range only touches the compared value", () => {
    expect(mark(0.7, 0.72, 0.7)).toBeNull()
    expect(mark(0.6, 0.7, 0.7)).toBe("rate")
    expect(mark(0.7, 0.7, 0.7)).toBeNull()
  })

  it("marks any number built on fewer than 3 graded trials", () => {
    const twoGraded = [
      testTrial(),
      testTrial(),
      testTrial({ verdict: "ungraded" }),
    ]
    expect(mark(1, 1, null, twoGraded)).toBe("few-trials")
    expect(mark(0, 1, 0.5, twoGraded)).toBe("few-trials")
    expect(mark(1, 1, null, threeTrials)).toBeNull()
  })
})

describe("trustReasons", () => {
  it("counts only the shaky trials behind this number", () => {
    const [first, second] = threeTrials
    const summary = {
      stale_trials: [first, second],
      uncertain_trials: [first, testTrial({ config_slug: "another" })],
    }
    expect(trustReasons(threeTrials, summary)).toEqual([
      { reason: "stale", count: 2 },
      { reason: "undecided", count: 1 },
    ])
  })

  it("names each gap that could change a verdict, with its graded trials", () => {
    const timedOut = "run stopped at its timeout"
    const trials = [
      testTrial({ record_gaps: ["no steps recorded", timedOut] }),
      testTrial({ record_gaps: [timedOut, "diff truncated"] }),
      testTrial({ record_gaps: ["diff capture failed"] }),
      testTrial(),
      testTrial({ verdict: "error", record_gaps: ["diff truncated"] }),
    ]
    const summary = { stale_trials: [trials[3]], uncertain_trials: [] }
    expect(trustReasons(trials, summary)).toEqual([
      { reason: "stale", count: 1 },
      { reason: timedOut, count: 2 },
      { reason: "diff truncated", count: 1 },
      { reason: "diff capture failed", count: 1 },
    ])
  })

  it("gives the number of graded trials when there are too few", () => {
    const summary = { stale_trials: [], uncertain_trials: [] }
    expect(trustReasons([testTrial()], summary)).toEqual([
      { reason: "few-trials", count: 1 },
    ])
    expect(trustReasons(threeTrials, summary)).toEqual([])
  })
})
