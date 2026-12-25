import type {
  CheckTally,
  GraderDefinition,
  Summary,
  TrialListItem,
} from "@/lib/api"
import { groupBy } from "@/lib/data/groupBy"
import { matchesConfig } from "@/lib/data/matchesConfig"
import { isGraded } from "@/lib/data/passRate"

/** What `CheckResults.ran` counts, as the hover text of "of N". */
export const RAN_ON =
  "Trials this check ran on, without those where an earlier required check had failed or could not be graded"

export const REQUIRED_MEANING =
  "Required: failing this check settles the verdict"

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

export type OutcomeBracket = {
  name: string
  kind: string
  isFirst: boolean
  isLast: boolean
}

/**
 * For each check in run order, its place among neighbours that observe the same outcome, or
 * null where it observes one alone. A grader can put such checks apart, and each run of them
 * then has a bracket of its own.
 */
export function outcomeBrackets({
  checks,
  outcomes,
}: GraderDefinition): (OutcomeBracket | null)[] {
  const shared = outcomes.filter((outcome) => outcome.checks.length > 1)
  const observed = checks.map(({ name }) =>
    shared.find((outcome) => outcome.checks.includes(name))
  )
  return observed.map((outcome, index) =>
    outcome
      ? {
          name: outcome.name,
          kind: outcome.kind,
          isFirst: observed[index - 1] !== outcome,
          isLast: observed[index + 1] !== outcome,
        }
      : null
  )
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

export type TaskRate = {
  passed: number
  /** Errored and ungraded trials are in no pass rate, so they are not counted. */
  graded: number
}

/** The tasks worst first, ties in the eval's order, and those with no graded trial last. */
export function tasksByPassRate<Task extends { name: string }>(
  tasks: readonly Task[],
  trials: readonly TrialListItem[]
): { task: Task; rate: TaskRate }[] {
  const byTask = groupBy(trials.filter(isGraded), (trial) => trial.task)
  // Above every share, and finite so that two of them differ by 0 and keep their order.
  const share = ({ passed, graded }: TaskRate) =>
    graded === 0 ? 2 : passed / graded
  return tasks
    .map((task) => {
      const own = byTask.get(task.name) ?? []
      const passed = own.filter((trial) => trial.verdict === "pass").length
      return { task, rate: { passed, graded: own.length } }
    })
    .sort((a, b) => share(a.rate) - share(b.rate))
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
