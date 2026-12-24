import { type ComponentProps, useMemo } from "react"

import { isTooFewGraded } from "@/lib/data/trust"
import { navigate } from "@/lib/route"

import { leadSeries } from "./charts/leadSeries"
import { formatPercent } from "./format"
import { LineChartDialog } from "./LineChartDialog"

/**
 * A line chart over batches at full size, where a click on a point opens the trials of its
 * config and batch.
 */
export function BatchesDialog({
  previousRate,
  previousTrials,
  points,
  series,
  ...props
}: Omit<
  ComponentProps<typeof LineChartDialog>,
  "reference" | "onPointClick"
> & {
  /**
   * The pass rate in the previous batch, drawn as a dashed line. It is the accent config's,
   * or the first config's when none has the accent.
   */
  previousRate: number | null
  /** The graded trials behind `previousRate`, for the warning when they are too few. */
  previousTrials?: number
}) {
  const leadConfig = leadSeries(series)?.config
  const reference = useMemo(() => {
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
  return (
    <LineChartDialog
      {...props}
      points={points}
      series={series}
      reference={reference}
      onPointClick={(config, index) =>
        navigate("/failures", {
          filters: { config, batch: points[index].batchId },
        })
      }
    />
  )
}
