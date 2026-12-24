import { expect, it } from "vitest"

import type { TrialDetail, TrialVerdict } from "@/lib/api"
import { fixtureTrial, fixtureTrials } from "@/lib/fixtures"

import { recordWarnings, verdictReason } from "./trialRecord"

const details = fixtureTrials().map((trial) => {
  const detail = fixtureTrial(trial.task, trial.config_slug, trial.trial_id)
  if (!detail) throw new Error(`no detail for ${trial.trial_id}`)
  return detail
})

/** A copy, because the fixtures are shared between tests. */
function trialWith(accepts: (detail: TrialDetail) => boolean): TrialDetail {
  return structuredClone(details.find(accepts)!)
}

const hasVerdict = (verdict: TrialVerdict) => (detail: TrialDetail) =>
  detail.grade?.verdict === verdict

it("names the counted check that failed, and not a later uncounted one", () => {
  const detail = trialWith(
    ({ grade }) =>
      grade?.checks.some(
        (check) => check.name === "tests_pass" && check.verdict === "fail"
      ) ?? false
  )
  detail.grade!.checks.reverse()
  detail.grade!.checks.find(({ name }) => name === "lint_clean")!.verdict =
    "fail"
  expect(verdictReason(detail)).toMatchObject({
    title: "tests_pass",
    isRequired: true,
  })
})

it("names the check that could not decide", () => {
  expect(verdictReason(trialWith(hasVerdict("uncertain")))).toMatchObject({
    title: "diff_is_minimal",
    isRequired: false,
  })
})

it("gives the run's error when the agent failed and every check passed", () => {
  const detail = trialWith(hasVerdict("pass"))
  detail.run.status = "agent_error"
  detail.run.error = "exit code 1"
  detail.grade!.verdict = "fail"
  expect(verdictReason(detail)).toMatchObject({
    isCheck: false,
    note: "exit code 1",
  })
})

it("has no reason for a pass", () => {
  expect(verdictReason(trialWith(hasVerdict("pass")))).toBeNull()
})

it("warns only about the records that miss something", () => {
  const warned = details.map(recordWarnings).filter((list) => list.length > 0)
  expect(warned.flat().sort()).toEqual(["no steps recorded", "timed out"])
})

it("reads a failed diff capture from the flag and from an older error text", () => {
  const flagged = trialWith(hasVerdict("pass"))
  flagged.run.workspace = { diff_capture_failed: true }
  const older = trialWith(hasVerdict("pass"))
  older.run.error = "diff capture failed: git exited 128"
  expect(recordWarnings(flagged)).toContain("diff not captured")
  expect(recordWarnings(older)).toContain("diff not captured")
})
