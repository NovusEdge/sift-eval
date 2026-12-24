import { describe, expect, it } from "vitest"

import { fixtureSummary, fixtureTrials } from "../fixtures"
import { passRateRange, shakyTrialIds } from "./passRate"
import { testTrial } from "./testTrial"

const NONE = new Set<string>()

describe("passRateRange", () => {
  it("averages the tasks' rates, so a task with more trials weighs no more", () => {
    const trials = [
      testTrial({ task: "a", verdict: "pass" }),
      testTrial({ task: "a", verdict: "pass" }),
      testTrial({ task: "a", verdict: "pass" }),
      testTrial({ task: "b", verdict: "fail" }),
    ]
    expect(passRateRange(trials, NONE)?.rate).toBe(0.5)
  })

  it("matches the server's suite_pass_rate", () => {
    const { configs } = fixtureSummary()
    for (const [config, report] of Object.entries(configs)) {
      const range = passRateRange(fixtureTrials({ config }), NONE)
      expect(range?.rate).toBeCloseTo(report.suite_pass_rate ?? NaN, 10)
    }
  })

  it("leaves errored and ungraded trials out, and counts undecided as not passed", () => {
    const trials = [
      testTrial({ verdict: "pass" }),
      testTrial({ verdict: "uncertain" }),
      testTrial({ verdict: "error" }),
      testTrial({ verdict: "ungraded", status: "infra_error" }),
    ]
    expect(passRateRange(trials, NONE)?.rate).toBe(0.5)
  })

  it("moves each shaky trial once, even one that is stale and undecided", () => {
    const stalePass = testTrial({ verdict: "pass" })
    const staleAndUndecided = testTrial({ verdict: "uncertain" })
    const trials = [
      stalePass,
      staleAndUndecided,
      testTrial({ verdict: "pass" }),
      testTrial({ verdict: "fail" }),
    ]
    const shaky = shakyTrialIds({
      stale_trials: [stalePass, staleAndUndecided],
      uncertain_trials: [staleAndUndecided],
    })
    expect(passRateRange(trials, shaky)).toEqual({
      rate: 0.5,
      low: 0.25,
      high: 0.75,
    })
  })

  it("has no range when nothing was graded", () => {
    expect(passRateRange([], NONE)).toBeNull()
    expect(passRateRange([testTrial({ verdict: "error" })], NONE)).toBeNull()
  })
})
