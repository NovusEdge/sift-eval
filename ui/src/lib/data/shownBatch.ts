import type { TrialListItem } from "../api"
import type { Filters } from "../filterQuery"
import { groupByBatch, UNTRACKED } from "./batches"
import { startTimeRange } from "./dateRange"

/** The trials every filter but the batch one lets through, matched as the server matches. */
export function trialsOfEveryBatch(
  trials: readonly TrialListItem[],
  { experiment, agent, config, task, from, to }: Filters
): TrialListItem[] {
  const { since, until } = startTimeRange(from, to)
  return trials.filter(
    (trial) =>
      (!experiment || trial.experiment === experiment) &&
      (!agent || trial.agent_id === agent) &&
      (!config || trial.config_slug === config) &&
      (!task || trial.task === task) &&
      (!since || Date.parse(trial.started_at) >= Date.parse(since)) &&
      (!until || Date.parse(trial.started_at) < Date.parse(until))
  )
}

export type ShownBatch = {
  /** The one batch Overview shows, or undefined for every batch. */
  batch: string | undefined
  /** True when the address names no batch, so `batch` follows the newest one. */
  isNewest: boolean
}

/**
 * The batch of the address, else the newest one among the trials the other filters let
 * through. Trials of no batch have no newest, so they are shown with every batch.
 */
export function shownBatch(
  trials: readonly TrialListItem[],
  filters: Filters,
  asksForAll: boolean
): ShownBatch {
  if (filters.batch) return { batch: filters.batch, isNewest: false }
  if (asksForAll) return { batch: undefined, isNewest: false }
  const newest = groupByBatch(trialsOfEveryBatch(trials, filters)).findLast(
    ({ id }) => id !== UNTRACKED
  )
  return { batch: newest?.id, isNewest: newest !== undefined }
}
