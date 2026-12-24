import type { TrialListItem } from "../api"
import { groupByBatch } from "./batches"
import { isCalendarDay } from "./dateRange"
import { groupBy } from "./groupBy"
import { isGraded, suitePassRate } from "./passRate"

export type SeriesPoint = {
  batchId: string
  startedAt: string
  /** Keyed by config slug. A config with no graded trial in the batch is absent. */
  configs: Record<string, { rate: number; trials: number }>
}

/** One point for each batch, oldest first. `trials` counts the graded ones behind the rate. */
export function passRateSeries(
  trials: readonly TrialListItem[]
): SeriesPoint[] {
  return groupByBatch(trials).map((batch) => {
    const configs: SeriesPoint["configs"] = {}
    const graded = batch.trials.filter(isGraded)
    for (const [config, own] of groupBy(graded, (t) => t.config_slug)) {
      const rate = suitePassRate(own)
      if (rate !== null) configs[config] = { rate, trials: own.length }
    }
    return { batchId: batch.id, startedAt: batch.startedAt, configs }
  })
}

/**
 * Trials that started from one day to another, both included. Days are `YYYY-MM-DD` in
 * UTC, the zone sift records; null leaves that side open. A day that does not exist keeps
 * no trial, because the server refuses the same range.
 */
export function filterByDates(
  trials: readonly TrialListItem[],
  from: string | null,
  to: string | null
): TrialListItem[] {
  if ([from, to].some((day) => day && !isCalendarDay(day))) return []
  return trials.filter((trial) => {
    const day = trial.started_at.slice(0, "YYYY-MM-DD".length)
    return (!from || day >= from) && (!to || day <= to)
  })
}
