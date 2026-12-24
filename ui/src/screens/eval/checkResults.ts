import type {
  CheckTally,
  GraderDefinition,
  Summary,
  TrialListItem,
} from "@/lib/api"
import { matchesConfig } from "@/lib/data/matchesConfig"
import { isGraded } from "@/lib/data/passRate"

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
 * The grader's checks in run order with their results. `summary` holds every config and
 * task, and `config` and `task` pick from it here.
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

export type RunCounts = {
  trials: number
  agentErrors: number
  infraErrors: number
}

export function runCounts(trials: readonly TrialListItem[]): RunCounts {
  const withStatus = (status: TrialListItem["status"]) =>
    trials.filter((trial) => trial.status === status).length
  return {
    trials: trials.length,
    agentErrors: withStatus("agent_error"),
    infraErrors: withStatus("infra_error"),
  }
}

/** The trials' verdicts in the shape of a check's results; `ran` counts the graded ones. */
export function verdictResults(
  trials: readonly TrialListItem[]
): CheckResults & { ungraded: number } {
  const withVerdict = (verdict: TrialListItem["verdict"]) =>
    trials.filter((trial) => trial.verdict === verdict).length
  return {
    ran: trials.filter(isGraded).length,
    passed: withVerdict("pass"),
    undecided: withVerdict("uncertain"),
    failed: withVerdict("fail"),
    errors: withVerdict("error"),
    ungraded: withVerdict("ungraded"),
  }
}

function addUp(tallies: CheckTally[]): CheckResults {
  const total = (key: "ran" | "fail" | "uncertain" | "error") =>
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
