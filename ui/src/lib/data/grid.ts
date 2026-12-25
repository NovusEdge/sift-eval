import type { TrialListItem } from "../api"
import { groupBy } from "./groupBy"
import { isGraded } from "./passRate"

export type GridCell = {
  config: string
  /** In the order they ran, so the first is repeat 1. */
  trials: TrialListItem[]
  passed: number
}

export type GridRow = {
  task: string
  /** Passes over graded trials of every config, or null when none was graded. */
  passRate: number | null
  /** One for each config, in the grid's column order. */
  cells: GridCell[]
}

export type FailuresGrid = { configs: string[]; rows: GridRow[] }

/** Tasks against configs, worst task first; tasks with no graded trial come last. */
export function failuresGrid(
  trials: readonly TrialListItem[],
  /** Task and config pairs that get a row and a column whether or not they have a trial. */
  planned: readonly { task: string; config: string }[] = []
): FailuresGrid {
  const configs = [
    ...new Set([
      ...trials.map((trial) => trial.config_slug),
      ...planned.map((cell) => cell.config),
    ]),
  ].sort()
  const byTask = groupBy(trials, (trial) => trial.task)
  for (const { task } of planned) {
    if (!byTask.has(task)) byTask.set(task, [])
  }
  const rows = [...byTask].map(([task, own]) => ({
    task,
    passRate: pooledPassRate(own),
    cells: configs.map((config) => gridCell(config, own)),
  }))
  return { configs, rows: rows.sort(worstFirst) }
}

function gridCell(config: string, trialsOfTask: TrialListItem[]): GridCell {
  const trials = trialsOfTask
    .filter((trial) => trial.config_slug === config)
    .sort((a, b) => (runOrder(a) < runOrder(b) ? -1 : 1))
  return { config, trials, passed: countPassed(trials) }
}

/** The id settles the order of repeats that started in the same second. */
export function runOrder(trial: TrialListItem): string {
  return `${trial.started_at} ${trial.trial_id}`
}

function countPassed(trials: TrialListItem[]): number {
  return trials.filter((trial) => trial.verdict === "pass").length
}

function pooledPassRate(trials: TrialListItem[]): number | null {
  const graded = trials.filter(isGraded)
  return graded.length > 0 ? countPassed(graded) / graded.length : null
}

function worstFirst(a: GridRow, b: GridRow): number {
  const byRate = (a.passRate ?? Infinity) - (b.passRate ?? Infinity)
  // Two ungraded tasks give Infinity - Infinity, which is NaN and falls through to the name.
  return byRate || a.task.localeCompare(b.task)
}
