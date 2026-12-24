import { useMemo, useState } from "react"

import type { SeriesPoint } from "@/lib/data/series"

import type { Measure } from "./charts/measure"
import {
  type ChartSeries,
  MOST_NAMED_LINES,
  PassRateLine,
  type ReferenceRate,
} from "./charts/PassRateLine"
import { itemsInRange, type TimeRangeId } from "./charts/timeRange"
import { NothingToDraw } from "./NothingToDraw"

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
 * A full-size line chart in parts, for a caller to lay out: its time range, the choice of the
 * series it draws, and the chart. It draws the first few until another choice is picked, and
 * `reset` goes back to them and to every date, or to the range and configs it is given.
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
  const [pickedConfigs, setPickedConfigs] = useState<string[] | null>(null)

  const shownPoints = useMemo(
    () => itemsInRange(points, rangeId, ({ startedAt }) => startedAt),
    [points, rangeId]
  )
  // In the order of `series`, whatever order they were picked in.
  const shownSeries = useMemo(
    () =>
      pickedConfigs
        ? series.filter(({ config }) => pickedConfigs.includes(config))
        : series.slice(0, MOST_NAMED_LINES),
    [series, pickedConfigs]
  )
  // The points are oldest first, so a range only drops some from the start.
  const firstShown = points.length - shownPoints.length

  return {
    range: { value: rangeId, onChange: setRangeId },
    selection: { picked: shownSeries, onPick: setPickedConfigs },
    shownPoints,
    chart:
      series.length > 0 && shownSeries.length === 0 ? (
        <NothingToDraw>No config picked</NothingToDraw>
      ) : (
        <PassRateLine
          name={name}
          points={shownPoints}
          series={shownSeries}
          configCount={series.length}
          measure={measure}
          reference={reference}
          hasAxes
          onPointClick={
            onPointClick &&
            ((config, index) => onPointClick(config, firstShown + index))
          }
        />
      ),
    reset: (view?: { range?: TimeRangeId; configs?: string[] }) => {
      setRangeId(view?.range ?? "all")
      setPickedConfigs(view?.configs ?? null)
    },
  }
}
