import { useMemo } from "react"

import type { SeriesPoint } from "@/lib/data/series"
import { isTooFewGraded } from "@/lib/data/trust"
import { navigate } from "@/lib/route"

import { leadSeries } from "./charts/leadSeries"
import type { ChartSeries, ReferenceRate } from "./charts/PassRateLine"
import { formatPercent } from "./format"

/**
 * What a line chart over batches adds at full size: the previous batch as a dashed line, and
 * a click on a point that opens the trials of its config and batch.
 */
export function useBatchesChart({
  points,
  series,
  previousRate,
  previousTrials,
}: {
  points: SeriesPoint[]
  series: ChartSeries[]
  /**
   * The pass rate in the previous batch. It is the accent config's, or the first config's
   * when none has the accent.
   */
  previousRate: number | null
  /** The graded trials behind `previousRate`, for the warning when they are too few. */
  previousTrials?: number
}) {
  const leadConfig = leadSeries(series)?.config
  const reference = useMemo((): ReferenceRate | undefined => {
    if (previousRate === null) return undefined
    const label = `${leadConfig}, previous batch ${formatPercent(previousRate)}`
    if (previousTrials === undefined || !isTooFewGraded(previousTrials)) {
      return { rate: previousRate, label }
    }
    return {
      rate: previousRate,
      label: `${label}, ${previousTrials} graded, too few to rely on`,
      hasWarning: true,
    }
  }, [leadConfig, previousRate, previousTrials])

  const onPointClick = (config: string, index: number) =>
    navigate("/failures", {
      filters: { config, batch: points[index].batchId },
    })

  return { reference, onPointClick }
}
