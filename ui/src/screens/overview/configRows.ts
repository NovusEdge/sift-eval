import { gradingErrors, withoutGrade } from "@/components/sift/format"
import type { TrialListItem } from "@/lib/api"
import type { Consistency } from "@/lib/data/consistency"
import { groupBy } from "@/lib/data/groupBy"

import type { ConfigFigures } from "./figures"

/** What one config's row in the Overview table is drawn from. */
export type ConfigRow = {
  figures: ConfigFigures
  trials: TrialListItem[]
  /** Over graded trials only, so it is undefined when none was graded. */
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
  tasks: ({ consistency }) =>
    consistency
      ? [
          consistency.passEvery.length / consistency.tasks,
          consistency.passSometimes.length / consistency.tasks,
          consistency.tasks,
        ]
      : [null],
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

/** A table of more configs than this opens cut to the best rows of its sort. */
export const SHOWN_ROWS = 8

/** What of a cut table has been opened. */
export type OpenedRows = { isAll: boolean; showsUnrated: boolean }

export const CUT_ROWS: OpenedRows = { isAll: false, showsUnrated: false }

/** The rows of a ranked table that are drawn, and what its two controls read. */
export function shownRows(
  { rated, unrated }: { rated: ConfigRow[]; unrated: ConfigRow[] },
  { isAll, showsUnrated }: OpenedRows
) {
  const total = rated.length + unrated.length
  const isLong = total > SHOWN_ROWS
  const withoutRate =
    unrated.length === 1
      ? "1 config has no pass rate"
      : `${unrated.length} configs have no pass rate`
  const allLabel = isAll
    ? `Show the first ${SHOWN_ROWS}`
    : `Show all ${total} configs`
  // With nothing graded there is no ranking to keep short, and folding would empty the table.
  const foldsUnrated = isLong && rated.length > 0
  return {
    rated: isLong && !isAll ? rated.slice(0, SHOWN_ROWS) : rated,
    unrated: foldsUnrated && !showsUnrated ? [] : unrated,
    /** Null when no rated row is cut off; the line for the unrated opens those. */
    allLabel: rated.length > SHOWN_ROWS ? allLabel : null,
    /** Null when the unrated rows are always drawn. */
    unratedLabel: foldsUnrated && unrated.length > 0 ? withoutRate : null,
  }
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
