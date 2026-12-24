import type { TrialListItem } from "../api"
import { groupBy } from "./groupBy"
import { suitePassRate } from "./passRate"

/** The id of the group of trials with no batch, as the server names it in a summary. */
export const UNTRACKED = "untracked"

export type Batch = {
  id: string
  /** When its first trial started. */
  startedAt: string
  trials: TrialListItem[]
}

export type RateChange = {
  rate: number
  previousRate: number
  /** Positive when the pass rate went up. */
  change: number
  previousBatchId: string
}

/** Oldest first. */
export function groupByBatch(trials: readonly TrialListItem[]): Batch[] {
  return [...groupBy(trials, (trial) => trial.batch_id ?? UNTRACKED)]
    .map(([id, own]) => ({
      id,
      startedAt: own.map((trial) => trial.started_at).sort()[0],
      trials: own,
    }))
    .sort((a, b) => (runOrder(a) < runOrder(b) ? -1 : 1))
}

/** The id settles the order of batches that started in the same second. */
function runOrder(batch: Batch): string {
  return `${batch.startedAt} ${batch.id}`
}

/**
 * The latest batch before this one that ran the config, or null. Untracked trials come
 * from any number of runs, so they are never the previous batch and never have one.
 */
export function previousBatch(
  batches: readonly Batch[],
  batchId: string,
  configSlug: string
): Batch | null {
  const tracked = batches.filter((batch) => batch.id !== UNTRACKED)
  const position = tracked.findIndex((batch) => batch.id === batchId)
  const earlier = tracked.slice(0, Math.max(position, 0))
  return (
    earlier.findLast((batch) => trialsOf(batch, configSlug).length > 0) ?? null
  )
}

/** A config's pass rate in a batch against its previous one, or null when either is missing. */
export function changeAgainstPrevious(
  batches: readonly Batch[],
  batchId: string,
  configSlug: string
): RateChange | null {
  const current = batches.find((batch) => batch.id === batchId)
  const previous = previousBatch(batches, batchId, configSlug)
  if (!current || !previous) return null
  const rate = suitePassRate(trialsOf(current, configSlug))
  const previousRate = suitePassRate(trialsOf(previous, configSlug))
  if (rate === null || previousRate === null) return null
  return {
    rate,
    previousRate,
    change: rate - previousRate,
    previousBatchId: previous.id,
  }
}

function trialsOf(batch: Batch, configSlug: string): TrialListItem[] {
  return batch.trials.filter((trial) => trial.config_slug === configSlug)
}
