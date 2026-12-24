import type { CheckTally, Summary } from "../api"
import { matchesConfig } from "./matchesConfig"

type CheckCounts = { name: string } & Pick<
  CheckTally,
  "ran" | "fail" | "uncertain" | "error"
>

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
 * A check's share of the failed trials, or null where no figure is right. `fail` also counts
 * a trial whose verdict is `error` because another check errored, so it can exceed
 * `failedTrials`.
 */
export function checkShare(fail: number, failedTrials: number): number | null {
  if (fail === 0 || fail > failedTrials) return null
  return fail / failedTrials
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
      }
      count.ran += tally.ran
      count.fail += tally.fail
      count.uncertain += tally.uncertain
      count.error += tally.error
      counts.set(name, count)
    }
  }
  return [...counts.values()].sort(
    (a, b) => b.fail - a.fail || b.uncertain - a.uncertain
  )
}
