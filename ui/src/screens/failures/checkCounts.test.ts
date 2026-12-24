import { expect, it } from "vitest"

import { fixtureSummary, fixtureTrials } from "@/lib/fixtures"

import { checkCounts } from "./checkCounts"

const summary = fixtureSummary()

it("adds the configs up and puts the check with most failures first", () => {
  expect(checkCounts(summary)).toEqual([
    { name: "tests_pass", fail: 22, uncertain: 0 },
    { name: "no_forbidden_files", fail: 7, uncertain: 0 },
    { name: "lint_clean", fail: 4, uncertain: 0 },
    { name: "diff_is_minimal", fail: 2, uncertain: 11 },
  ])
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

it("lets a bare config name match its slugs, and nothing that only starts like it", () => {
  const report = summary.configs.fast
  const configs = { "fast@a": report, "fast@b": report, "faster@a": report }
  const failures = (counts: { fail: number }[]) =>
    counts.reduce((sum, { fail }) => sum + fail, 0)
  expect(failures(checkCounts({ configs }, { config: "fast" }))).toBe(
    2 * failures(checkCounts({ configs: { fast: report } }))
  )
})
