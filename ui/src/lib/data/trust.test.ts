import { describe, expect, it } from "vitest"

import { testTrial } from "./testTrial"
import { changeWarning, rateWarning, trustMark, trustReasons } from "./trust"

const NOTHING_SHAKY = { stale_trials: [], uncertain_trials: [] }

/** Trials of one task, the first `passes` of them passing. */
const trialsOf = (count: number, passes: number) =>
  Array.from({ length: count }, (_, i) =>
    testTrial({ verdict: i < passes ? "pass" : "fail" })
  )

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
    expect(trustReasons([testTrial()], NOTHING_SHAKY)).toEqual([
      { reason: "few-trials", count: 1 },
    ])
    expect(trustReasons(threeTrials, NOTHING_SHAKY)).toEqual([])
  })
})

describe("rateWarning and changeWarning", () => {
  // Three of four pass and one passing trial is stale, so the rate is 0.5 to 0.75.
  const trials = trialsOf(4, 3)
  const summary = { ...NOTHING_SHAKY, stale_trials: [trials[0]] }
  const warningsAgainst = (rate: number) => ({
    rate: rateWarning(trials, summary, { threshold: 0.05, comparedWith: rate }),
    change: changeWarning(trials, { rate, trials: trialsOf(4, 1) }, summary),
  })
  const oneStale = { reasons: [{ reason: "stale", count: 1 }], shakyTrials: 1 }

  it("warns about the rate when a wide range leaves the change as it is", () => {
    expect(warningsAgainst(0.25)).toEqual({ rate: oneStale, change: null })
  })

  it("warns about the change instead when the range crosses the previous rate", () => {
    expect(warningsAgainst(0.6)).toEqual({ rate: null, change: oneStale })
  })

  it("warns about a change when either batch has fewer than 3 graded trials", () => {
    const change = (count: number, previousCount: number) => {
      const previous = { rate: 0, trials: trialsOf(previousCount, 0) }
      return changeWarning(trialsOf(count, count), previous, NOTHING_SHAKY)
    }
    expect(change(3, 3)).toBeNull()
    expect(change(2, 3)?.reasons).toEqual([{ reason: "few-trials", count: 2 }])
    expect(change(3, 2)?.reasons.map(({ count }) => count)).toEqual([2])
    expect(change(1, 2)?.reasons.map(({ count }) => count)).toEqual([1, 2])
  })
})
