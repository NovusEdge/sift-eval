import { type RefObject, useMemo, useState } from "react"

import { rgb, usePalette } from "@/components/dither-kit/palette"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"
import type { SeriesPoint } from "@/lib/data/series"
import { cn } from "@/lib/utils"

import {
  type ChartSeries,
  PassRateLine,
  type ReferenceRate,
} from "./charts/PassRateLine"
import { pointsInRange } from "./charts/points"
import { GrowingDialog } from "./GrowingDialog"

const RANGES = [
  { id: "7d", days: 7, label: "Last 7 days" },
  { id: "30d", days: 30, label: "Last 30 days" },
  { id: "90d", days: 90, label: "Last 90 days" },
  { id: "all", days: null, label: "All dates" },
]

/**
 * A line chart at full size. The range and the hidden series are the dialog's own state,
 * and closing it does not reset them.
 */
export function ChartDialog({
  open,
  onOpenChange,
  originRef,
  title,
  points,
  series,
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
  reference?: ReferenceRate
  /** `index` is the point's position in `points`, whatever range is chosen. */
  onPointClick?: (config: string, index: number) => void
}) {
  const [rangeId, setRangeId] = useState("30d")
  const [hiddenConfigs, setHiddenConfigs] = useState<string[]>([])

  const days = RANGES.find(({ id }) => id === rangeId)?.days ?? null
  const shownPoints = useMemo(() => pointsInRange(points, days), [points, days])
  const shownSeries = useMemo(
    () => series.filter(({ config }) => !hiddenConfigs.includes(config)),
    [series, hiddenConfigs]
  )
  // A range only drops points from the old end.
  const firstShown = points.length - shownPoints.length

  const toggleSeries = (config: string) =>
    setHiddenConfigs((hidden) =>
      hidden.includes(config)
        ? hidden.filter((other) => other !== config)
        : [...hidden, config]
    )

  return (
    <GrowingDialog
      open={open}
      onOpenChange={onOpenChange}
      originRef={originRef}
      title={title}
      controls={
        <ToggleGroup
          aria-label="Time range"
          variant="outline"
          size="lg"
          spacing={0}
          value={[rangeId]}
          // Pressing the chosen range again would clear it; a range is always chosen.
          onValueChange={([chosen]) => chosen && setRangeId(chosen)}
        >
          {RANGES.map(({ id, label }) => (
            <ToggleGroupItem
              key={id}
              value={id}
              title={label}
              aria-label={label}
              className="px-3.5! font-mono font-normal text-muted aria-pressed:bg-raised aria-pressed:text-text"
            >
              {id}
            </ToggleGroupItem>
          ))}
        </ToggleGroup>
      }
    >
      <div className="flex flex-wrap items-center gap-2">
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
      </div>
      <div className="min-h-0 flex-1">
        <PassRateLine
          points={shownPoints}
          series={shownSeries}
          reference={reference}
          hasAxes
          onPointClick={
            onPointClick &&
            ((config, index) => onPointClick(config, firstShown + index))
          }
        />
      </div>
    </GrowingDialog>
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
