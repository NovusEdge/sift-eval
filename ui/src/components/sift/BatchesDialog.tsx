import type { ComponentProps } from "react"

import { LineChartDialog } from "./LineChartDialog"
import { useBatchesChart } from "./useBatchesChart"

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
}: Omit<ComponentProps<typeof LineChartDialog>, "reference" | "onPointClick"> &
  Pick<
    Parameters<typeof useBatchesChart>[0],
    "previousRate" | "previousTrials"
  >) {
  const batches = useBatchesChart({
    points,
    series,
    previousRate,
    previousTrials,
  })
  return (
    <LineChartDialog {...props} {...batches} points={points} series={series} />
  )
}
