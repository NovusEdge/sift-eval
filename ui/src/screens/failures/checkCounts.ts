import type { CheckCount } from "@/components/sift/charts/CheckBars"
import type { Summary } from "@/lib/api"

/**
 * How many trials each check failed or left undecided, the most failures first. A trial counts
 * under every counted check that failed it. `config` and `task` are applied here because the
 * summary endpoint has no such filters.
 */
export function checkCounts(
  summary: Pick<Summary, "configs">,
  { config, task }: { config?: string; task?: string } = {}
): CheckCount[] {
  const counts = new Map<string, CheckCount>()
  for (const [slug, report] of Object.entries(summary.configs)) {
    if (config && !matchesConfig(slug, config)) continue
    for (const [name, check] of Object.entries(report.checks)) {
      const tally = task ? check.tasks[task] : check
      if (!tally) continue
      const count = counts.get(name) ?? { name, fail: 0, uncertain: 0 }
      count.fail += tally.fail
      count.uncertain += tally.uncertain
      counts.set(name, count)
    }
  }
  return [...counts.values()].sort(
    (a, b) => b.fail - a.fail || b.uncertain - a.uncertain
  )
}

/** As the trial list matches it: a slug, or a bare name for all of its `name@model` slugs. */
function matchesConfig(slug: string, config: string): boolean {
  return slug === config || slug.startsWith(`${config}@`)
}
