import { type RefObject, useState } from "react"

import { ChartDialog } from "./ChartDialog"
import { type LineChartOptions, useLineChart } from "./useLineChart"

/**
 * A line chart at full size. The range and the hidden series are the dialog's own state, and
 * start over each time it opens, so that it opens as the chart in its tile.
 */
export function LineChartDialog({
  open,
  onOpenChange,
  originRef,
  title,
  ...options
}: Omit<LineChartOptions, "name"> & {
  open: boolean
  onOpenChange: (open: boolean) => void
  /** The tile it grows from and shrinks back to. */
  originRef: RefObject<Element | null>
  title: string
}) {
  const { range, keys, chart, reset } = useLineChart({
    ...options,
    name: title,
  })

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
      legend={
        <>
          {keys}
          <p className="ml-auto font-mono text-xs text-muted">
            click a series to hide it
            {options.onPointClick && " · click a point to open its trials"}
          </p>
        </>
      }
    >
      {chart}
    </ChartDialog>
  )
}
