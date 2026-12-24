import { expect, it } from "vitest"

import type { GraderDefinition, TrialListItem } from "@/lib/api"
import {
  fixtureDefinition,
  fixtureSummary,
  fixtureTrials,
} from "@/lib/fixtures"

import { checkChain, runCounts, verdictResults } from "./checkResults"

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

it("counts the verdicts of graded trials, and the ungraded ones apart", () => {
  const [trial] = fixtureTrials()
  const verdicts = ["pass", "pass", "uncertain", "fail", "error", "ungraded"]
  const trials = verdicts.map(
    (verdict) => ({ ...trial, verdict }) as TrialListItem
  )
  expect(verdictResults(trials)).toEqual({
    ran: 5,
    passed: 2,
    undecided: 1,
    failed: 1,
    errors: 1,
    ungraded: 1,
  })
})

it("counts the runs that ended in an error by whose error it was", () => {
  const [trial] = fixtureTrials()
  const statuses = ["ok", "agent_error", "agent_error", "infra_error"]
  const trials = statuses.map(
    (status) => ({ ...trial, status }) as TrialListItem
  )
  expect(runCounts(trials)).toEqual({
    trials: 4,
    agentErrors: 2,
    infraErrors: 1,
  })
})

it("does not use counts that come from another grader", () => {
  const chain = checkChain(grader, { ...summary, grader: "strict" })
  expect(chain.every(({ results }) => results === null)).toBe(true)
})
