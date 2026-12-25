import { gradingErrors, withoutGrade } from "@/components/sift/format"
import type { TrialListItem } from "@/lib/api"
import { type Consistency, outcomesByState } from "@/lib/data/consistency"
import { groupBy } from "@/lib/data/groupBy"

import type { ConfigFigures } from "./figures"

/** What one config's row in the Overview table is drawn from. */
export type ConfigRow = {
  figures: ConfigFigures
  trials: TrialListItem[]
  /** Undefined for a config with no trial. */
  consistency: Consistency | undefined
}

export type SortKey =
  "passRate" | "lastBatch" | "outcomes" | "cost" | "trials" | "tasks"

export type Sort = { key: SortKey; direction: "ascending" | "descending" }

/** The direction of a column's first click: the best first. */
export const FIRST_DIRECTION: Record<SortKey, Sort["direction"]> = {
  passRate: "descending",
  lastBatch: "descending",
  outcomes: "descending",
  cost: "ascending",
  trials: "descending",
  tasks: "descending",
}

export const DEFAULT_SORT: Sort = {
  key: "passRate",
  direction: FIRST_DIRECTION.passRate,
}

/** The values a column compares, the first that differs deciding. Null sorts last. */
const SORT_VALUES: Record<SortKey, (row: ConfigRow) => (number | null)[]> = {
  passRate: ({ figures }) => [figures.passRate?.rate ?? null],
  lastBatch: ({ figures }) => [figures.lastBatch?.rate ?? null],
  // Most passed, then fewest failed.
  outcomes: ({ figures }) => [figures.passed, -figures.failed],
  cost: ({ figures }) => [figures.averageCostUsd],
  trials: ({ trials }) => [trials.length],
  // By share, so a config that ran more tasks does not lead for that alone.
  tasks: ({ consistency }) => {
    if (!consistency) return [null]
    const { fail, mixed, pass } = outcomesByState(consistency)
    const drawn = fail.length + mixed.length + pass.length
    if (drawn === 0) return [null]
    return [pass.length / drawn, mixed.length / drawn, drawn]
  },
}

function compareBy(sort: Sort, a: ConfigRow, b: ConfigRow): number {
  const sign = sort.direction === "ascending" ? 1 : -1
  const left = SORT_VALUES[sort.key](a)
  const right = SORT_VALUES[sort.key](b)
  for (const [index, value] of left.entries()) {
    const other = right[index]
    if (value === other) continue
    // A missing value is last in both directions.
    if (value === null) return 1
    if (other === null || other === undefined) return -1
    return sign * (value - other)
  }
  return 0
}

/** Equal rows go best pass rate first, then most trials, then by name. */
function compareTied(a: ConfigRow, b: ConfigRow): number {
  return (
    (b.figures.passRate?.rate ?? -1) - (a.figures.passRate?.rate ?? -1) ||
    b.trials.length - a.trials.length ||
    (a.figures.config < b.figures.config ? -1 : 1)
  )
}

/**
 * One config's trials by task, the lowest share passed first, then by name. The share is over
 * every trial, graded or not, because that is the figure printed on the line.
 */
export function tasksByShare(own: readonly TrialListItem[]) {
  return [...groupBy(own, (trial) => trial.task)]
    .map(([task, trials]) => ({
      task,
      trials,
      passed: trials.filter(({ verdict }) => verdict === "pass").length,
    }))
    .sort(
      (a, b) =>
        a.passed / a.trials.length - b.passed / b.trials.length ||
        a.task.localeCompare(b.task)
    )
}

/** How a config's trials ended where that was neither a pass nor a fail, or not the agent's answer. */
export function troubles(
  figures: ConfigFigures,
  trials: readonly TrialListItem[]
): string[] {
  const agentErrors = trials.filter(({ status }) => status === "agent_error")
  const timeouts = agentErrors.filter(({ record_gaps }) =>
    record_gaps.includes("run stopped at its timeout")
  ).length
  const infraErrors = trials.filter(
    ({ status, verdict }) => status === "infra_error" && verdict === "ungraded"
  ).length
  const ungradedAgentErrors = agentErrors.filter(
    ({ verdict }) => verdict === "ungraded"
  ).length
  // The ungraded trials that no error count above already names.
  const otherUngraded = figures.ungraded - infraErrors - ungradedAgentErrors
  const counted = (count: number, one: string) =>
    count > 0 && `${count} ${one}${count === 1 ? "" : "s"}`
  return [
    counted(timeouts, "timeout"),
    counted(agentErrors.length - timeouts, "agent error"),
    counted(infraErrors, "infra error"),
    figures.errored > 0 && gradingErrors(figures.errored),
    otherUngraded > 0 && withoutGrade(otherUngraded),
  ].filter((text) => typeof text === "string")
}

/** What a row says in place of a pass rate. */
export function whyUnrated(
  figures: ConfigFigures,
  trials: readonly TrialListItem[]
): string {
  const hasNeverRun = trials.every(({ status }) => status === "infra_error")
  const reasons = troubles(figures, trials).join(", ")
  return `${hasNeverRun ? "never ran" : "ran, not graded"}: ${reasons}`
}

/**
 * The rows with a pass rate and the rows without one, each in the sort's order. They are
 * apart so that a config with nothing graded never ranks among the graded ones.
 */
export function rankConfigRows(
  rows: readonly ConfigRow[],
  sort: Sort
): { rated: ConfigRow[]; unrated: ConfigRow[] } {
  const sorted = [...rows].sort(
    (a, b) => compareBy(sort, a, b) || compareTied(a, b)
  )
  return {
    rated: sorted.filter(({ figures }) => figures.passRate !== null),
    unrated: sorted.filter(({ figures }) => figures.passRate === null),
  }
}
