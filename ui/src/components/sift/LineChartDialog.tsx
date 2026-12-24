import { type RefObject, useState } from "react"

import type { TrialListItem } from "@/lib/api"

import { ChartDialog } from "./ChartDialog"
import { LineLegend } from "./LineLegend"
import { SeriesPicker } from "./SeriesPicker"
import { type LineChartOptions, useLineChart } from "./useLineChart"

/**
 * A line chart at full size. The range and the picked series are the dialog's own state, and
 * start over each time it opens, so that it opens on the series its tile names.
 */
export function LineChartDialog({
  open,
  onOpenChange,
  originRef,
  title,
  trials,
  ...options
}: Omit<LineChartOptions, "name"> & {
  /** Those behind the points, for the pass rates in the choice of configs. */
  trials: TrialListItem[]
  open: boolean
  onOpenChange: (open: boolean) => void
  /** The tile it grows from and shrinks back to. */
  originRef: RefObject<Element | null>
  title: string
}) {
  const { range, selection, shownPoints, chart, reset } = useLineChart({
    ...options,
    name: title,
  })
  // The chart's range counts back from its newest batch, which can be older than the newest
  // trial, so the pass rates start where the chart does.
  const chartStart = Date.parse(shownPoints[0]?.startedAt)
  const trialsInRange =
    range.value === "all"
      ? trials
      : trials.filter((trial) => Date.parse(trial.started_at) >= chartStart)

  // On opening, since on closing the chart would change while the dialog shrinks away.
  const [wasOpen, setWasOpen] = useState(open)
  if (open !== wasOpen) {
    setWasOpen(open)
    if (open) reset()
  }

  return (
    <ChartDialog
      open={open}
      onOpenChange={onOpenChange}
      originRef={originRef}
      title={title}
      range={range}
      controls={
        <SeriesPicker
          series={options.series}
          {...selection}
          trials={trialsInRange}
        />
      }
      legend={
        <>
          <LineLegend series={selection.picked} limit={Infinity} />
          {options.onPointClick && (
            <p className="ml-auto font-mono text-xs text-muted">
              click a point to open its trials
            </p>
          )}
        </>
      }
    >
      {chart}
    </ChartDialog>
  )
}
