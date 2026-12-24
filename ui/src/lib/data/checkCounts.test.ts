import { expect, it } from "vitest"

import { fixtureSummary, fixtureTrials } from "../fixtures"
import { checkCounts, checkShare, failedTrialCount } from "./checkCounts"

const summary = fixtureSummary()

it("gives no share without failed trials, or for more trials than failed", () => {
  expect(checkShare(1, 4)).toBe(0.25)
  expect(checkShare(1, 0)).toBeNull()
  expect(checkShare(3, 1)).toBeNull()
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
  expect(checkCounts(summary)).toEqual([
    { name: "tests_pass", ran: 113, fail: 22, uncertain: 0, error: 0 },
    { name: "no_forbidden_files", ran: 120, fail: 7, uncertain: 0, error: 0 },
    { name: "lint_clean", ran: 91, fail: 4, uncertain: 0, error: 0 },
    { name: "diff_is_minimal", ran: 87, fail: 2, uncertain: 11, error: 0 },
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
