import type { CheckCount } from "@/components/sift/charts/CheckBars"
import type { CheckTally, Summary } from "@/lib/api"
import { matchesConfig } from "@/lib/data/matchesConfig"

type FailureCount = CheckCount & Pick<CheckTally, "error">

/**
 * How many trials each check failed, left undecided or could not grade, the most failures
 * first. A trial counts under every counted check that failed it. `config` and `task` are
 * applied here because the summary endpoint has no such filters.
 */
export function checkCounts(
  summary: Pick<Summary, "configs">,
  { config, task }: { config?: string; task?: string } = {}
): FailureCount[] {
  const counts = new Map<string, FailureCount>()
  for (const [slug, report] of Object.entries(summary.configs)) {
    if (!matchesConfig(slug, config)) continue
    for (const [name, check] of Object.entries(report.checks)) {
      const tally = task ? check.tasks[task] : check
      if (!tally) continue
      const count = counts.get(name) ?? {
        name,
        fail: 0,
        uncertain: 0,
        error: 0,
      }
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
