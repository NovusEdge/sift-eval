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
  expect(
    chain.map(({ name, results }) => [
      name,
      results?.failed,
      results?.undecided,
    ])
  ).toEqual([
    ["no_forbidden_files", 7, 0],
    ["tests_pass", 22, 0],
    ["lint_clean", 4, 0],
    ["diff_is_minimal", 2, 11],
  ])
  for (const { results } of chain) {
    const { ran, passed, undecided, failed, errors } = results!
    expect(passed + undecided + failed + errors).toBe(ran)
  }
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
