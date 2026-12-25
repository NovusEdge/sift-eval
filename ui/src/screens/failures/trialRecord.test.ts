import { expect, it } from "vitest"

import type { TrialDetail, TrialVerdict } from "@/lib/api"
import { fixtureTrial, fixtureTrials } from "@/lib/fixtures"

import reasonCases from "./reasonCases.json"
import {
  diffState,
  recordWarnings,
  shortReason,
  verdictReason,
} from "./trialRecord"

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
    aside: "required",
  })
})

it("names the check that could not decide", () => {
  expect(verdictReason(trialWith(hasVerdict("uncertain")))).toMatchObject({
    title: "diff_is_minimal",
    aside: null,
  })
})

it("gives the crash as the reason when a check failed too", () => {
  const detail = trialWith(
    ({ run, grade }) =>
      run.status === "ok" &&
      (grade?.checks.some(
        (check) => check.name === "tests_pass" && check.verdict === "fail"
      ) ??
        false)
  )
  Object.assign(detail.run, {
    status: "agent_error",
    exit_code: 1,
    error: "TypeError: cannot read the config",
  })
  expect(verdictReason(detail)).toMatchObject({
    title: "The agent crashed",
    isCheck: false,
    aside: "exit code 1",
    note: "TypeError: cannot read the config",
    failedChecks: ["tests_pass"],
  })
})

it("does not call a timeout or a lost diff a crash", () => {
  const timedOut = trialWith(({ run }) => run.timed_out)
  expect(verdictReason(timedOut)?.title).toBe("The agent timed out")

  const lostDiff = trialWith(hasVerdict("pass"))
  lostDiff.grade!.verdict = "fail"
  Object.assign(lostDiff.run, {
    status: "agent_error",
    error: "Workspace diff capture failed (corrupted or deleted .git)",
  })
  expect(verdictReason(lostDiff)).toMatchObject({
    title: "The diff could not be captured",
    failedChecks: [],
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

it("tells a diff that was never taken from one with no changes", () => {
  const unchanged = trialWith(hasVerdict("pass"))
  const infraError = structuredClone(unchanged)
  infraError.run.status = "infra_error"
  const noWorkspace = structuredClone(unchanged)
  noWorkspace.run.workspace = null
  expect([unchanged, infraError, noWorkspace].map(diffState)).toEqual([
    "complete",
    "not taken",
    "not taken",
  ])
  // Nothing was lost, so there is nothing to warn about.
  expect(recordWarnings(infraError)).toEqual(recordWarnings(unchanged))
})

// The same table is read by tests/test_saved_trials.py, for the server's `reason`.
it.each(reasonCases)("gives the list's reason: $name", (trialCase) => {
  const { run, grade, reason } = trialCase as unknown as Pick<
    TrialDetail,
    "run" | "grade"
  > & { reason: string | null }
  // The table leaves out what only the box's "required" mark reads.
  const graded = grade && { ...grade, hash_inputs: {} }
  expect(shortReason({ run, grade: graded })).toBe(reason)
})
