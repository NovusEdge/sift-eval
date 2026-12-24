import { expect, it } from "vitest"

import { fixtureSummary, fixtureTrials } from "../fixtures"
import { checkCounts, checkShare, failedTrialCount } from "./checkCounts"

const summary = fixtureSummary()

it("gives no share without failed trials, or for more trials than failed", () => {
  const counted = (fail: number) => ({ fail, failedTrials: null })
  expect(checkShare(counted(1), 4)).toBe(0.25)
  expect(checkShare(counted(1), 0)).toBeNull()
  expect(checkShare(counted(3), 1)).toBeNull()
})

it("takes the server's count of failed trials over every trial the check failed", () => {
  // Three failed, two of them on trials another check's error graded.
  expect(checkShare({ fail: 3, failedTrials: 1 }, 2)).toBe(0.5)
  expect(checkShare({ fail: 3, failedTrials: 0 }, 2)).toBeNull()
})

it("ranks checks by the failed trials the server counts, not by every trial they failed", () => {
  const tally = (fail: number, failed_trials: number) => ({
    layer: "outcome",
    ran: 9,
    fail,
    uncertain: 0,
    error: 0,
    failed_trials,
    tasks: {},
  })
  const configs = {
    only: {
      ...summary.configs.fast,
      // `loud` failed five trials, four of them graded error by another check.
      checks: { loud: tally(5, 1), quiet: tally(3, 3) },
    },
  }
  expect(checkCounts({ configs }).map(({ name }) => name)).toEqual([
    "quiet",
    "loud",
  ])
})

it("counts the failed trials of the chosen config and task", () => {
  const filters = { config: "fast", task: "migrate-orm-models" }
  expect(failedTrialCount(summary, filters)).toBe(
    fixtureTrials({ ...filters, verdict: "fail" }).length
  )
  expect(failedTrialCount(summary, { config: "fast" })).toBe(
    fixtureTrials({ config: "fast", verdict: "fail" }).length
  )
  expect(failedTrialCount(summary)).toBe(
    fixtureTrials({ verdict: "fail" }).length
  )
})

it("adds the configs up and puts the check with most failures first", () => {
  const counts = (
    name: string,
    ran: number,
    fail: number,
    uncertain: number
  ) => ({ name, ran, fail, uncertain, error: 0, failedTrials: fail })
  expect(checkCounts(summary)).toEqual([
    counts("tests_pass", 113, 22, 0),
    counts("no_forbidden_files", 120, 7, 0),
    counts("lint_clean", 91, 4, 0),
    counts("diff_is_minimal", 87, 2, 11),
  ])
})

it("adds up a check's grading errors, for one task when it is chosen", () => {
  const withErrors = structuredClone(summary)
  const task = "migrate-orm-models"
  for (const { checks } of Object.values(withErrors.configs)) {
    checks.tests_pass.error = 9
    checks.tests_pass.tasks[task].error = 4
  }
  const errorsOf = (filters: { config?: string; task?: string }) =>
    checkCounts(withErrors, filters).find(({ name }) => name === "tests_pass")
      ?.error
  expect(errorsOf({})).toBe(27)
  expect(errorsOf({ config: "fast", task })).toBe(4)
})

it("counts only the chosen config and task", () => {
  const filters = { config: "fast", task: "migrate-orm-models" }
  const counts = checkCounts(summary, filters)
  const total = (key: "fail" | "uncertain") =>
    counts.reduce((sum, count) => sum + count[key], 0)
  expect(total("fail")).toBe(
    fixtureTrials({ ...filters, verdict: "fail" }).length
  )
  expect(total("uncertain")).toBe(
    fixtureTrials({ ...filters, verdict: "uncertain" }).length
  )
  expect(total("fail")).toBeGreaterThan(0)
})
