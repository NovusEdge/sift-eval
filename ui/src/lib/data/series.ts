import type { TrialListItem } from "../api"
import { groupByBatch } from "./batches"
import { groupBy } from "./groupBy"
import { isGraded, suitePassRate } from "./passRate"

export type SeriesPoint = {
  batchId: string
  name?: string
  startedAt: string
  /** Keyed by config slug. A config with no graded trial in the batch is absent. */
  configs: Record<string, { rate: number; trials: number }>
}

/** A batch no config has a value in would take a place on the axis with nothing drawn at it. */
export const hasValue = ({ configs }: SeriesPoint) =>
  Object.keys(configs).length > 0

/**
 * One point for each batch with a graded trial, oldest first. `trials` counts the graded
 * ones behind the rate.
 */
export function passRateSeries(
  trials: readonly TrialListItem[]
): SeriesPoint[] {
  return groupByBatch(trials)
    .map((batch) => {
      const configs: SeriesPoint["configs"] = {}
      const graded = batch.trials.filter(isGraded)
      for (const [config, own] of groupBy(graded, (t) => t.config_slug)) {
        const rate = suitePassRate(own)
        if (rate !== null) configs[config] = { rate, trials: own.length }
      }
      const { id: batchId, name, startedAt } = batch
      return { batchId, name, startedAt, configs }
    })
    .filter(hasValue)
}
