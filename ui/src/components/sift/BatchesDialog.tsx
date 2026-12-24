import { type ComponentProps, useMemo } from "react"

import { navigate } from "@/lib/route"

import { formatPercent } from "./format"
import { LineChartDialog } from "./LineChartDialog"

/**
 * A line chart over batches at full size, where a click on a point opens the trials of its
 * config and batch.
 */
export function BatchesDialog({
  previousRate,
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
}) {
  const lead = series.find(({ color }) => color === "accent") ?? series.at(0)
  const leadConfig = lead?.config
  const reference = useMemo(
    () =>
      previousRate === null
        ? undefined
        : {
            rate: previousRate,
            label: `${leadConfig}, previous batch ${formatPercent(previousRate)}`,
          },
    [leadConfig, previousRate]
  )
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
