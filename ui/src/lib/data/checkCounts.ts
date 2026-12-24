import type { CheckTally, Summary } from "../api"
import { matchesConfig } from "./matchesConfig"

type CheckCounts = { name: string } & Pick<
  CheckTally,
  "ran" | "fail" | "uncertain" | "error"
> & {
    /** The trials it failed that were graded `fail`; null from a server that does not say. */
    failedTrials: number | null
  }

/** The trials with a fail verdict, picked by `config` and `task` as `checkCounts` picks. */
export function failedTrialCount(
  summary: Pick<Summary, "configs">,
  { config, task }: { config?: string; task?: string } = {}
): number {
  let failed = 0
  for (const [slug, report] of Object.entries(summary.configs)) {
    if (!matchesConfig(slug, config)) continue
    failed += task ? (report.tasks[task]?.fail ?? 0) : report.counts.fail
  }
  return failed
}

/**
 * A check's share of the trials graded `fail`, or null where no figure is right. Without
 * the server's own count it falls back to `fail`, which also counts a trial graded `error`
 * because another check errored: that can exceed all failed trials, and it can overstate.
 */
export function checkShare(
  { fail, failedTrials }: Pick<CheckCounts, "fail" | "failedTrials">,
  allFailedTrials: number
): number | null {
  const failed = failedTrials ?? fail
  if (failed === 0 || failed > allFailedTrials) return null
  return failed / allFailedTrials
}

/**
 * How many trials each check ran on, failed, left undecided or could not grade, the most
 * failures first. A trial counts under every counted check that failed it. `summary` holds
 * every config and task, and `config` and `task` pick from it here.
 */
export function checkCounts(
  summary: Pick<Summary, "configs">,
  { config, task }: { config?: string; task?: string } = {}
): CheckCounts[] {
  const counts = new Map<string, CheckCounts>()
  for (const [slug, report] of Object.entries(summary.configs)) {
    if (!matchesConfig(slug, config)) continue
    for (const [name, check] of Object.entries(report.checks)) {
      const tally = task ? check.tasks[task] : check
      if (!tally) continue
      const count = counts.get(name) ?? {
        name,
        ran: 0,
        fail: 0,
        uncertain: 0,
        error: 0,
        failedTrials: 0,
      }
      count.ran += tally.ran
      count.fail += tally.fail
      count.uncertain += tally.uncertain
      count.error += tally.error
      // One tally without the count leaves the sum unknown.
      count.failedTrials =
        count.failedTrials === null || tally.failed_trials === undefined
          ? null
          : count.failedTrials + tally.failed_trials
      counts.set(name, count)
    }
  }
  // By the count the lists print, which is not `fail` where the server gives its own.
  const failed = ({ fail, failedTrials }: CheckCounts) => failedTrials ?? fail
  return [...counts.values()].sort(
    (a, b) => failed(b) - failed(a) || b.uncertain - a.uncertain
  )
}
