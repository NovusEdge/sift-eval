import { expect, it } from "vitest"

import type { GraderDefinition } from "@/lib/api"
import {
  fixtureDefinition,
  fixtureSummary,
  fixtureTrials,
} from "@/lib/fixtures"

import { checkChain } from "./checkResults"

const summary = fixtureSummary()
const grader = fixtureDefinition(summary.suite)!.graders[0]

it("keeps the run order and adds up every config's trials", () => {
  const chain = checkChain(grader, summary)
  expect(chain.map(({ name, results }) => ({ name, ...results }))).toEqual([
    {
      name: "no_forbidden_files",
      ran: 120,
      passed: 113,
      undecided: 0,
      failed: 7,
      errors: 0,
    },
    {
      name: "tests_pass",
      ran: 113,
      passed: 91,
      undecided: 0,
      failed: 22,
      errors: 0,
    },
    {
      name: "lint_clean",
      ran: 91,
      passed: 87,
      undecided: 0,
      failed: 4,
      errors: 0,
    },
    {
      name: "diff_is_minimal",
      ran: 87,
      passed: 74,
      undecided: 11,
      failed: 2,
      errors: 0,
    },
  ])
})

it("does not count a grading error as a pass", () => {
  const report = summary.configs.fast
  const tally = { ran: 5, fail: 1, uncertain: 1, error: 1 }
  const checks = { tests_pass: { ...tally, layer: "outcome", tasks: {} } }
  const configs = { fast: { ...report, checks } }
  const chain = checkChain(grader, { ...summary, configs })
  const { results } = chain.find(({ name }) => name === "tests_pass")!
  expect(results).toMatchObject({ passed: 2, errors: 1 })
})

it("counts only the chosen config and task", () => {
  const filters = { config: "fast", task: "migrate-orm-models" }
  const failed = checkChain(grader, summary, filters).reduce(
    (sum, { results }) => sum + (results?.failed ?? 0),
    0
  )
  expect(failed).toBeGreaterThan(0)
  expect(failed).toBe(fixtureTrials({ ...filters, verdict: "fail" }).length)
})

it("lets a bare config name match its slugs, and nothing that only starts like it", () => {
  const report = summary.configs.fast
  const configs = { "fast@a": report, "fast@b": report, "faster@a": report }
  const [first] = checkChain(
    grader,
    { ...summary, configs },
    { config: "fast" }
  )
  expect(first.results?.ran).toBe(2 * report.checks[first.name].ran)
})

it("has no results for a check that never ran, instead of zero failures", () => {
  const added = {
    name: "added",
    type: "command",
    layer: "outcome",
    required: false,
  }
  const withNewCheck: GraderDefinition = {
    ...grader,
    checks: [...grader.checks, added],
  }
  expect(checkChain(withNewCheck, summary).at(-1)?.results).toBeNull()
})

it("does not use counts that come from another grader", () => {
  const chain = checkChain(grader, { ...summary, grader: "strict" })
  expect(chain.every(({ results }) => results === null)).toBe(true)
})
