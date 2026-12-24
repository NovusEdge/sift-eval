import { describe, expect, it } from "vitest"

import { isShaky, passRateRange, shakyTrialIds } from "./passRate"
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

  it("gives the same rate to task rates that add up to the same share", () => {
    const repeats = (task: string, passes: number) =>
      Array.from({ length: 5 }, (_, i) =>
        testTrial({ task, verdict: i < passes ? "pass" : "fail" })
      )
    const oneAndTwo = [...repeats("a", 1), ...repeats("b", 2)]
    const threeAndNone = [...repeats("a", 3), ...repeats("b", 0)]
    expect(passRateRange(oneAndTwo, NONE)?.rate).toBe(
      passRateRange(threeAndNone, NONE)?.rate
    )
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

  it("moves each shaky trial once, even one shaky for every reason", () => {
    const stalePass = testTrial({ verdict: "pass" })
    const staleAndUndecided = testTrial({
      verdict: "uncertain",
      record_gaps: ["no steps recorded", "diff truncated"],
    })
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

  it("moves a trial with an incomplete record that the summary does not name", () => {
    const trials = [
      testTrial({ verdict: "pass", record_gaps: ["diff truncated"] }),
      testTrial({ verdict: "fail" }),
    ]
    expect(passRateRange(trials, NONE)).toEqual({
      rate: 0.5,
      low: 0,
      high: 0.5,
    })
  })

  it("does not move a trial for having no steps", () => {
    const noSteps = testTrial({ record_gaps: ["no steps recorded"] })
    expect(isShaky(noSteps, NONE)).toBe(false)
    expect(passRateRange([noSteps], NONE)).toEqual({ rate: 1, low: 1, high: 1 })
  })

  it.each(["ungraded", "error"] as const)(
    "keeps an %s trial with a gap out of the range, since it is not in the rate",
    (verdict) => {
      const unrated = testTrial({ verdict, record_gaps: ["diff truncated"] })
      expect(isShaky(unrated, NONE)).toBe(false)
      expect(passRateRange([testTrial(), unrated], NONE)).toEqual({
        rate: 1,
        low: 1,
        high: 1,
      })
    }
  )

  it("adds a stale errored trial to both ends, though the rate leaves it out", () => {
    // Grading it again gives it a verdict, and so a place in the rate.
    const staleError = testTrial({ verdict: "error" })
    const trials = [testTrial({ verdict: "pass" }), staleError]
    expect(passRateRange(trials, new Set([staleError.trial_id]))).toEqual({
      rate: 1,
      low: 0.5,
      high: 1,
    })
  })

  it("has no range when nothing was graded", () => {
    expect(passRateRange([], NONE)).toBeNull()
    expect(passRateRange([testTrial({ verdict: "error" })], NONE)).toBeNull()
  })
})
