import type { CheckTally, GraderDefinition, Summary } from "@/lib/api"

/** Trials by what the check said about them. */
export type CheckResults = {
  /** Leaves out trials where an earlier required check had failed or could not be graded. */
  ran: number
  passed: number
  undecided: number
  failed: number
  errors: number
}

export type ChainCheck = GraderDefinition["checks"][number] & {
  /** Null when no trial has a result from this check. */
  results: CheckResults | null
}

/**
 * The grader's checks in run order with their results. `config` and `task` are applied here
 * because the summary endpoint has no such filters.
 */
export function checkChain(
  grader: GraderDefinition,
  /** Null while it loads and when it failed to: the checks then have no results. */
  summary: Pick<Summary, "configs" | "grader"> | null,
  { config, task }: { config?: string; task?: string } = {}
): ChainCheck[] {
  // Two graders can use one name for different checks.
  const configs = summary?.grader === grader.name ? summary.configs : {}
  const reports = Object.entries(configs)
    .filter(([slug]) => matchesConfig(slug, config))
    .map(([, report]) => report)

  return grader.checks.map((check) => {
    const tallies = reports.flatMap((report) => {
      const tally = report.checks[check.name]
      return (task ? tally?.tasks[task] : tally) ?? []
    })
    return { ...check, results: tallies.length > 0 ? addUp(tallies) : null }
  })
}

function addUp(tallies: CheckTally[]): CheckResults {
  const total = (key: keyof CheckTally) =>
    tallies.reduce((sum, tally) => sum + tally[key], 0)
  const ran = total("ran")
  const failed = total("fail")
  const undecided = total("uncertain")
  const errors = total("error")
  return {
    ran,
    passed: ran - failed - undecided - errors,
    undecided,
    failed,
    errors,
  }
}

/** As the trial list matches it: a slug, or a bare name for all of its `name@model` slugs. */
function matchesConfig(slug: string, config: string | undefined): boolean {
  return !config || slug === config || slug.startsWith(`${config}@`)
}
