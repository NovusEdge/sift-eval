import { type RefObject, useMemo, useState } from "react"

import { rgb, usePalette } from "@/components/dither-kit/palette"
import type { SeriesPoint } from "@/lib/data/series"
import { cn } from "@/lib/utils"

import type { Measure } from "./charts/measure"
import {
  type ChartSeries,
  PassRateLine,
  type ReferenceRate,
} from "./charts/PassRateLine"
import { itemsInRange, type TimeRangeId } from "./charts/timeRange"
import { ChartDialog } from "./ChartDialog"

/**
 * A line chart at full size. The range and the hidden series are the dialog's own state,
 * and closing it does not reset them.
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
  const [rangeId, setRangeId] = useState<TimeRangeId>("30d")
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

function SeriesKey({
  series: { config, color, isDotted },
  isShown,
  onToggle,
}: {
  series: ChartSeries
  isShown: boolean
  onToggle: () => void
}) {
  const palette = usePalette()
  return (
    <button
      type="button"
      title={`${isShown ? "Hide" : "Show"} ${config}`}
      aria-pressed={isShown}
      onClick={onToggle}
      className={cn(
        "flex cursor-pointer items-center gap-2 rounded-sm border border-line px-2.5 py-1.5 font-mono outline-ring hover:bg-raised focus-visible:outline-2",
        !isShown && "border-dashed text-muted"
      )}
    >
      <span
        className={cn("w-3.5 border-t-[3px]", isDotted && "border-dotted")}
        style={{
          borderColor: isShown ? rgb(palette[color].fill) : "var(--color-line)",
        }}
      />
      {config}
    </button>
  )
}
