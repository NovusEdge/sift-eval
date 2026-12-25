import type { TrialListItem } from "../api"
import { groupBy } from "./groupBy"
import { isGraded } from "./passRate"

/** The id of the group of trials with no batch, as the server names it in a summary. */
export const UNTRACKED = "untracked"

export type Batch = {
  id: string
  /** Absent for a batch that was given none. */
  name?: string
  /** When its first trial started. */
  startedAt: string
  trials: TrialListItem[]
}

/** Oldest first. */
export function groupByBatch(trials: readonly TrialListItem[]): Batch[] {
  return [...groupBy(trials, (trial) => trial.batch_id ?? UNTRACKED)]
    .map(([id, own]) => ({
      id,
      name: own[0].batch_name ?? undefined,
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
 * The latest batch before this one with a graded trial, or null. With a config, only its
 * trials count, and the batch holds no others. Untracked trials come from any number of runs,
 * so they are never the previous batch and never have one.
 */
export function previousBatch(
  batches: readonly Batch[],
  batchId: string,
  configSlug?: string
): Batch | null {
  const tracked = batches.filter((batch) => batch.id !== UNTRACKED)
  const position = tracked.findIndex((batch) => batch.id === batchId)
  const earlier = tracked.slice(0, Math.max(position, 0)).map((batch) => ({
    ...batch,
    trials: batch.trials.filter(
      (trial) => !configSlug || trial.config_slug === configSlug
    ),
  }))
  return earlier.findLast(({ trials }) => trials.some(isGraded)) ?? null
}
