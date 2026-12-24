import { useMemo, useState } from "react"

import type { SeriesPoint } from "@/lib/data/series"

import type { Measure } from "./charts/measure"
import {
  type ChartSeries,
  PassRateLine,
  type ReferenceRate,
} from "./charts/PassRateLine"
import { itemsInRange, type TimeRangeId } from "./charts/timeRange"
import { SeriesKey } from "./SeriesKey"

export type LineChartOptions = {
  /** What the chart is called, for screen readers. */
  name?: string
  /** Every point there is, oldest first; the range is applied here. */
  points: SeriesPoint[]
  series: ChartSeries[]
  measure?: Measure
  reference?: ReferenceRate
  /** `index` is the point's position in `points`, whatever range is chosen. */
  onPointClick?: (config: string, index: number) => void
}

/**
 * A full-size line chart in parts, for a caller to lay out: its time range, the keys that
 * hide and show its series, and the chart. `reset` goes back to every date and series.
 */
export function useLineChart({
  name,
  points,
  series,
  measure,
  reference,
  onPointClick,
}: LineChartOptions) {
  // The tile shows every point, so opening the chart must not drop any.
  const [rangeId, setRangeId] = useState<TimeRangeId>("all")
  const [hiddenConfigs, setHiddenConfigs] = useState<string[]>([])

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

  return {
    range: { value: rangeId, onChange: setRangeId },
    keys: series.map((entry) => (
      <SeriesKey
        key={entry.config}
        series={entry}
        isShown={!hiddenConfigs.includes(entry.config)}
        onToggle={() => toggleSeries(entry.config)}
      />
    )),
    chart: (
      <PassRateLine
        name={name}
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
    ),
    reset: () => {
      setRangeId("all")
      setHiddenConfigs([])
    },
  }
}
