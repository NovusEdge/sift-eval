import type { GradeVerdict, TrialDetail } from "@/lib/api"

export type VerdictReason = {
  verdict: GradeVerdict
  /** The deciding check's name, or what went wrong when no check decided. */
  title: string
  /** True when the title is a check's name. */
  isCheck: boolean
  isRequired: boolean
  note: string
}

/**
 * What settled a verdict other than pass: the first counted check, in run order, that has the
 * trial's own verdict. sift fails a trial whose agent errored even when every check passed, and
 * does not grade one its own setup broke, so there the run's error is the reason.
 */
export function verdictReason({
  run,
  grade,
}: Pick<TrialDetail, "run" | "grade">): VerdictReason | null {
  const verdict = grade?.verdict ?? "error"
  if (verdict === "pass") return null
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
      isRequired: spec?.required ?? false,
      note: check.notes,
    }
  }
  const note = run.error ?? grade?.checker_errors.join(", ") ?? ""
  if (!note) return null
  return {
    verdict,
    title: run.error ? "The run failed" : "The grader failed",
    isCheck: false,
    isRequired: false,
    note,
  }
}

export type DiffState = "complete" | "truncated" | "not captured"

export function diffState({ run }: Pick<TrialDetail, "run">): DiffState {
  // Trials saved before sift had the flag carry only the error text.
  const isMissing =
    run.workspace?.diff_capture_failed ||
    run.error?.includes("diff capture failed")
  if (isMissing) return "not captured"
  return run.workspace?.diff_truncated ? "truncated" : "complete"
}

/** Why a trial's record is incomplete, in the panel's words; empty when it is whole. */
export function recordWarnings(
  detail: Pick<TrialDetail, "run" | "trace">
): string[] {
  const diff = diffState(detail)
  return [
    ...(detail.run.timed_out ? ["timed out"] : []),
    ...(detail.trace.length === 0 ? ["no steps recorded"] : []),
    ...(diff === "complete" ? [] : [`diff ${diff}`]),
  ]
}
