import { type RefObject, useMemo, useState } from "react"

import type { SeriesPoint } from "@/lib/data/series"

import type { Measure } from "./charts/measure"
import {
  type ChartSeries,
  PassRateLine,
  type ReferenceRate,
} from "./charts/PassRateLine"
import { itemsInRange, type TimeRangeId } from "./charts/timeRange"
import { ChartDialog } from "./ChartDialog"
import { SeriesKey } from "./SeriesKey"

/**
 * A line chart at full size. The range and the hidden series are the dialog's own state, and
 * start over each time it opens, so that it opens as the chart in its tile.
 */
export function LineChartDialog({
  open,
  onOpenChange,
  originRef,
  title,
  points,
  series,
  measure,
  reference,
  onPointClick,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  /** The tile it grows from and shrinks back to. */
  originRef: RefObject<Element | null>
  title: string
  /** Every point there is, oldest first; the dialog applies the range itself. */
  points: SeriesPoint[]
  series: ChartSeries[]
  measure?: Measure
  reference?: ReferenceRate
  /** `index` is the point's position in `points`, whatever range is chosen. */
  onPointClick?: (config: string, index: number) => void
}) {
  // The tile shows every point, so opening the dialog must not drop any.
  const [rangeId, setRangeId] = useState<TimeRangeId>("all")
  const [hiddenConfigs, setHiddenConfigs] = useState<string[]>([])

  // On opening, since on closing the chart would change while the dialog shrinks away.
  const [wasOpen, setWasOpen] = useState(open)
  if (open !== wasOpen) {
    setWasOpen(open)
    if (open) {
      setRangeId("all")
      setHiddenConfigs([])
    }
  }

  const shownPoints = useMemo(
    () => itemsInRange(points, rangeId, ({ startedAt }) => startedAt),
    [points, rangeId]
  )
  const shownSeries = useMemo(
    () => series.filter(({ config }) => !hiddenConfigs.includes(config)),
    [series, hiddenConfigs]
  )
  // The points are oldest first, so a range only drops some from the start.
  const firstShown = points.length - shownPoints.length

  const toggleSeries = (config: string) =>
    setHiddenConfigs((hidden) =>
      hidden.includes(config)
        ? hidden.filter((other) => other !== config)
        : [...hidden, config]
    )

  return (
    <ChartDialog
      open={open}
      onOpenChange={onOpenChange}
      originRef={originRef}
      title={title}
      range={{ value: rangeId, onChange: setRangeId }}
      legend={
        <>
          {series.map((entry) => (
            <SeriesKey
              key={entry.config}
              series={entry}
              isShown={!hiddenConfigs.includes(entry.config)}
              onToggle={() => toggleSeries(entry.config)}
            />
          ))}
          <p className="ml-auto font-mono text-xs text-muted">
            click a series to hide it
            {onPointClick && " · click a point to open its trials"}
          </p>
        </>
      }
    >
      <PassRateLine
        name={title}
        points={shownPoints}
        series={shownSeries}
        measure={measure}
        reference={reference}
        hasAxes
        onPointClick={
          onPointClick &&
          ((config, index) => onPointClick(config, firstShown + index))
        }
      />
    </ChartDialog>
  )
}
