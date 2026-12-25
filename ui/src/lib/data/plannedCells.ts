import type { BatchProgress, TrialListItem } from "@/lib/api"
import type { Filters } from "@/lib/filterQuery"

/** The trials of one task and config that running batches have still to finish. */
export type PlannedCell = {
  task: string
  config: string
  running: number
  waiting: number
}

/** `trials` is the list under `filters`. Cells with nothing left to finish are left out. */
export function plannedCells(
  batches: readonly BatchProgress[],
  trials: readonly TrialListItem[],
  filters: Filters
): PlannedCell[] {
  const { batch, config, task, experiment, agent, from, to } = filters
  // A trial that has not run has no experiment, agent or start time to match.
  if (experiment || agent || from || to) return []

  // The two lists are asked for apart, so a trial can be finished in one and in flight in
  // the other.
  const finished = new Set(trials.map((trial) => trial.trial_id))
  const cells = new Map<string, PlannedCell>()
  for (const run of batches) {
    if (run.state !== "running" || (batch && batch !== run.batch_id)) continue
    for (const planned of run.cells) {
      if (config && planned.config !== config) continue
      if (task && planned.task !== task) continue
      const isOfCell = (other: { task: string }, slug: string) =>
        other.task === planned.task && slug === planned.config
      const running = run.in_flight.filter(
        (trial) =>
          isOfCell(trial, trial.config) && !finished.has(trial.trial_id)
      ).length
      const done = trials.filter(
        (trial) =>
          trial.batch_id === run.batch_id && isOfCell(trial, trial.config_slug)
      ).length
      const waiting = Math.max(0, planned.trials - running - done)
      if (running + waiting === 0) continue

      const key = cellKey(planned.task, planned.config)
      const sum = cells.get(key)
      cells.set(key, {
        task: planned.task,
        config: planned.config,
        running: (sum?.running ?? 0) + running,
        waiting: (sum?.waiting ?? 0) + waiting,
      })
    }
  }
  return [...cells.values()]
}

export const cellKey = (task: string, config: string) =>
  JSON.stringify([task, config])

/** The configs of the trials in their order, then those only planned, by name. */
export function withPlannedConfigs(
  ordered: readonly string[],
  planned: readonly PlannedCell[]
): string[] {
  const added = new Set(planned.map((cell) => cell.config))
  for (const config of ordered) added.delete(config)
  return [...ordered, ...[...added].sort()]
}

type StillToFinish = Pick<PlannedCell, "running" | "waiting">

/** One config's cells added up over its tasks. */
export function plannedOfConfig(
  planned: readonly PlannedCell[],
  config: string
): StillToFinish {
  const own = planned.filter((cell) => cell.config === config)
  return {
    running: own.reduce((sum, cell) => sum + cell.running, 0),
    waiting: own.reduce((sum, cell) => sum + cell.waiting, 0),
  }
}

/**
 * For a config with no trial under `filters`: whether that is because the batch they name
 * did not run it.
 */
export function isOutsideBatch(
  batches: readonly BatchProgress[],
  filters: Filters,
  config: string
): boolean {
  const { batch, ...others } = filters
  if (!batch) return false
  const plan = batches.find((run) => run.batch_id === batch)?.cells ?? []
  if (plan.length > 0) return !plan.some((cell) => cell.config === config)
  // A finished batch reports no plan. Its missing trials are the evidence, unless another
  // filter could be what hides them.
  return !Object.values(others).some(Boolean)
}

/** "1 running, 2 waiting", or "" when the cell has neither. */
export function plannedText(cell: StillToFinish | undefined): string {
  if (!cell) return ""
  return [
    cell.running > 0 && `${cell.running} running`,
    cell.waiting > 0 && `${cell.waiting} waiting`,
  ]
    .filter(Boolean)
    .join(", ")
}
