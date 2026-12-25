import type { GradeVerdict, RunRecord, TrialDetail } from "@/lib/api"

export type VerdictReason = {
  verdict: GradeVerdict
  /** The deciding check's name, or what went wrong with the run or the grader. */
  title: string
  /** True when the title is a check's name. */
  isCheck: boolean
  /** Shown beside the title: "required" for such a check, or the agent's exit code. */
  aside: string | null
  note: string
  /** The counted checks that failed as well, when the agent's own failure is the reason. */
  failedChecks: string[]
}

/**
 * What settled a verdict other than pass. sift fails a trial whose agent errored before it looks
 * at the checks, so that error comes first. Otherwise it is the first counted check, in run
 * order, that has the trial's own verdict. A trial that sift's own setup broke has no grade, so
 * there the run's error is the reason.
 */
export function verdictReason({
  run,
  grade,
}: Pick<TrialDetail, "run" | "grade">): VerdictReason | null {
  const verdict = grade?.verdict ?? "error"
  if (verdict === "pass") return null
  if (run.status === "agent_error") {
    const failed = grade?.checks.filter(
      (result) => result.counted && result.verdict === "fail"
    )
    return {
      verdict,
      title: agentErrorTitle(run),
      isCheck: false,
      aside: run.exit_code === null ? null : `exit code ${run.exit_code}`,
      note: run.error ?? "",
      failedChecks: failed?.map(({ name }) => name) ?? [],
    }
  }
  const check = grade?.checks.find(
    (result) => result.counted && result.verdict === verdict
  )
  if (check) {
    const spec = grade?.hash_inputs.grader?.checks.find(
      ({ name }) => name === check.name
    )
    return {
      verdict,
      title: check.name,
      isCheck: true,
      aside: spec?.required ? "required" : null,
      note: check.notes,
      failedChecks: [],
    }
  }
  const note = run.error ?? grade?.checker_errors.join(", ") ?? ""
  if (!note) return null
  return {
    verdict,
    title: run.error ? "The run failed" : "The grader failed",
    isCheck: false,
    aside: null,
    note,
    failedChecks: [],
  }
}

const SHORT_TITLES: Record<string, string> = {
  "The agent timed out": "timed out",
  "The diff could not be captured": "diff not captured",
  "The agent crashed": "agent crashed",
  "The run failed": "run failed",
  "The grader failed": "grader failed",
}

/** The `reason` the server's trial list gives this trial, for the fixtures' list. */
export function shortReason(
  detail: Pick<TrialDetail, "run" | "grade">
): string | null {
  const reason = verdictReason(detail)
  if (!reason) return null
  return reason.isCheck ? reason.title : SHORT_TITLES[reason.title]
}

/** sift records a timeout and a lost diff as `agent_error` too, and neither is a crash. */
function agentErrorTitle({ timed_out, error }: RunRecord): string {
  if (timed_out) return "The agent timed out"
  // An agent that also crashed has its own error in front of this text.
  if (error?.startsWith("Workspace diff capture failed")) {
    return "The diff could not be captured"
  }
  return "The agent crashed"
}

/** "not captured" is a diff that was lost; "not taken" is one sift never tried to take. */
export type DiffState = "complete" | "truncated" | "not captured" | "not taken"

export function diffState({ run }: Pick<TrialDetail, "run">): DiffState {
  // Trials saved before sift had the flag carry only the error text.
  const isMissing =
    run.workspace?.diff_capture_failed ||
    run.error?.includes("diff capture failed")
  if (isMissing) return "not captured"
  // sift skips the diff of an infra_error run, whose record then reads as one with no changes.
  if (!run.workspace || run.status === "infra_error") return "not taken"
  return run.workspace.diff_truncated ? "truncated" : "complete"
}

/** Why a trial's record is incomplete, in the trial screen's words; empty when it is whole. */
export function recordWarnings(
  detail: Pick<TrialDetail, "run" | "trace">
): string[] {
  const diff = diffState(detail)
  const isDiffIncomplete = diff === "truncated" || diff === "not captured"
  return [
    ...(detail.run.timed_out ? ["timed out"] : []),
    ...(detail.trace.length === 0 ? ["no steps recorded"] : []),
    ...(isDiffIncomplete ? [`diff ${diff}`] : []),
  ]
}

/** Why a trial's grade may no longer hold. */
export function gradeWarnings({ stale }: Pick<TrialDetail, "stale">): string[] {
  return stale ? ["the grader has changed since this trial was graded"] : []
}
