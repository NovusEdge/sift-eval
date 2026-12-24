import type { TrialListItem } from "@/lib/api"

export type FindingCounts = {
  passed: number
  failed: number
  undecided: number
  /** Passed, failed or undecided. */
  graded: number
  /** The count in words, as the bar's label. */
  said: string
}

/** How the trials of a finding came out. A trial without a grade is in no figure. */
export function findingCounts(trials: readonly TrialListItem[]): FindingCounts {
  const count = (verdict: TrialListItem["verdict"]) =>
    trials.filter((trial) => trial.verdict === verdict).length
  const passed = count("pass")
  const failed = count("fail")
  const undecided = count("uncertain")
  const graded = passed + failed + undecided
  const said =
    graded === 0
      ? `${trials.length} no verdict`
      : `${passed} of ${graded} passed`
  return { passed, failed, undecided, graded, said }
}

/**
 * A finding's detail without the count the bar's label already says. The rules write
 * "0 of 6 passed, 20 of 34 under the other configs": beside a bar labelled "0 of 6 passed"
 * only the second half is news.
 */
export function detailBeside(detail: string, said: string): string {
  if (!detail.startsWith(said)) return detail
  return detail.slice(said.length).replace(/^[,.]?\s*/, "")
}
