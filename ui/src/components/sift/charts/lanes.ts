import type { TrialListItem } from "@/lib/api"
import { UNTRACKED } from "@/lib/data/batches"
import { groupBy } from "@/lib/data/groupBy"
import type { SeriesPoint } from "@/lib/data/series"
import {
  isTooFewGraded,
  taskSetChange,
  type TrustReason,
} from "@/lib/data/trust"

import { changeInPoints } from "../changeInPoints"
import { leadSeries } from "./leadSeries"
import type { Measure } from "./measure"
import type { ChartSeries } from "./PassRateLine"

/** One batch the config has a value in. */
export type LaneStop = {
  /** The batch's place in the points. */
  index: number
  batchId: string
  value: number
  /** Every trial the config ran in the batch, graded or not. */
  trials: TrialListItem[]
  /** Why the step from the config's batch before is not like for like. */
  taskChange: TrustReason | null
}

export type Lane = {
  config: string
  color: "accent" | "silver"
  shape: ChartSeries["shape"]
  /** Oldest first; empty for a config with no value in any batch. */
  stops: LaneStop[]
  /** Why the change to the newest value needs a mark. */
  warnings: TrustReason[]
}

export const latestOf = ({ stops }: Lane) => stops.at(-1)?.value ?? null

/**
 * One lane for each series, the highest latest value first and those without a value last.
 * A tie keeps the order of `series`.
 */
export function lanesOf(
  points: readonly SeriesPoint[],
  series: readonly ChartSeries[],
  trials: readonly TrialListItem[],
  measure: Measure
): Lane[] {
  const lead = leadSeries(series)?.config
  const trialsOfConfig = groupBy(trials, (trial) => trial.config_slug)
  const lanes = series.map(({ config, shape }): Lane => {
    const byBatch = groupBy(
      trialsOfConfig.get(config) ?? [],
      (trial) => trial.batch_id ?? UNTRACKED
    )
    const stops: LaneStop[] = []
    const gradedCounts: number[] = []
    points.forEach(({ batchId, configs }, index) => {
      const own = configs[config]
      if (!own) return
      const ran = byBatch.get(batchId) ?? []
      const before = stops.at(-1)?.trials
      stops.push({
        index,
        batchId,
        value: own.rate,
        trials: ran,
        taskChange: before ? taskSetChange(ran, before) : null,
      })
      gradedCounts.push(own.trials)
    })

    const warnings: TrustReason[] = []
    const taskChange = stops.at(-1)?.taskChange
    if (taskChange) warnings.push(taskChange)
    // Only a share rests on graded trials; a cost over two trials is what they cost.
    const fewest = Math.min(...gradedCounts.slice(-2))
    if (measure.isShare && stops.length > 0 && isTooFewGraded(fewest)) {
      warnings.push({ reason: "few-trials", count: fewest })
    }
    const color = config === lead ? "accent" : "silver"
    return { config, color, shape, stops, warnings }
  })
  return lanes.sort(
    (a, b) => (latestOf(b) ?? -Infinity) - (latestOf(a) ?? -Infinity)
  )
}

/**
 * The change from the batch before to the newest, as it is printed: points for a share, else
 * the measure's own format. Null for a config with one batch or none.
 */
export function laneChange({ stops }: Lane, measure: Measure): string | null {
  const now = stops.at(-1)
  const before = stops.at(-2)
  if (!now || !before) return null
  const difference = now.value - before.value
  const sign = difference > 0 ? "+" : "-"
  if (measure.isShare) {
    const points = changeInPoints(now.value, before.value)
    return points === 0 ? "=" : `${sign}${Math.abs(points)}`
  }
  if (measure.format(now.value) === measure.format(before.value)) return "="
  return `${sign}${measure.format(Math.abs(difference))}`
}

/**
 * How many lanes a box of this height shows. Where they do not all fit, the line that counts
 * the rest takes its own room, and one lane is shown even in a box too low for it.
 */
export function lanesThatFit(
  height: number,
  laneCount: number,
  { laneHeight, moreHeight }: { laneHeight: number; moreHeight: number }
): number {
  if (laneCount * laneHeight <= height) return laneCount
  return Math.max(1, Math.floor((height - moreHeight) / laneHeight))
}
