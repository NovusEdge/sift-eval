import { TriangleAlert } from "lucide-react"
import {
  type ReactNode,
  type RefObject,
  useMemo,
  useRef,
  useState,
} from "react"

import { rgb, usePalette } from "@/components/dither-kit/palette"
import { useChartDimensions } from "@/components/dither-kit/use-chart-dimensions"
import type { ShakyTrials } from "@/lib/data/passRate"
import type { SeriesPoint } from "@/lib/data/series"
import type { TrialListItem } from "@/lib/api"
import { cn } from "@/lib/utils"

import { reasonText } from "../reasonText"
import { DitherArea } from "./DitherArea"
import { LaneDialog } from "./LaneDialog"
import { type Lane, laneChange, lanesOf, lanesThatFit, latestOf } from "./lanes"
import type { Measure } from "./measure"
import type { ChartSeries } from "./PassRateLine"
import { startLabels } from "./points"
import { ShapePath } from "./SeriesShape"

const LANE_HEIGHT = 40
const MORE_HEIGHT = 24
/** Keeps a mark on the plot's edge inside its box. */
const EDGE = 5

/** Under 22rem the change column goes, so that the figures and the plot keep their room. */
const COLUMNS =
  "grid grid-cols-[minmax(0,11rem)_minmax(2rem,1fr)_4rem] items-center gap-3 @[22rem]:grid-cols-[minmax(0,11rem)_minmax(2rem,1fr)_4rem_4.5rem]"
const CHANGE_CELL = "hidden @[22rem]:flex items-center justify-end gap-1"

export type ConfigDialogProps = {
  config: string
  open: boolean
  onOpenChange: (open: boolean) => void
  originRef: RefObject<Element | null>
}

export type LanesProps = {
  /** What the chart is called, for screen readers. */
  name: string
  points: SeriesPoint[]
  series: ChartSeries[]
  measure: Measure
  /** Those behind the points. */
  trials: TrialListItem[]
  /** Says which trials could move a pass rate. */
  summary: ShakyTrials
  /** Every lane, scrolling, in place of those that fit. */
  showsAll?: boolean
  /** Opens the whole chart at full size, from the line that counts the lanes left out. */
  onShowAll?: () => void
  /** The config's own dialog, where one can be opened from here. */
  renderConfigDialog?: (props: ConfigDialogProps) => ReactNode
}

/**
 * A lane for each config: its value over the batches, the newest value and the change from
 * the batch before. A lane opens a larger view of itself.
 */
export function Lanes({
  name,
  points,
  series,
  measure,
  trials,
  summary,
  showsAll = false,
  onShowAll,
  renderConfigDialog,
}: LanesProps) {
  const lanes = useMemo(
    () => lanesOf(points, series, trials, measure),
    [points, series, trials, measure]
  )
  // One scale for every lane, so that their heights can be compared.
  const top = measure.isShare
    ? 1
    : Math.max(0, ...lanes.flatMap((l) => l.stops.map((s) => s.value))) || 1
  const labels = startLabels(points)
  const { ref, size } = useChartDimensions<HTMLDivElement>()
  const fitting = showsAll
    ? lanes.length
    : lanesThatFit(size.height, lanes.length, {
        laneHeight: LANE_HEIGHT,
        moreHeight: MORE_HEIGHT,
      })
  const left = lanes.length - fitting

  const originRef = useRef<HTMLButtonElement>(null)
  const [openConfig, setOpenConfig] = useState<string | null>(null)
  const [isOpen, setIsOpen] = useState(false)
  const openLane = lanes.find(({ config }) => config === openConfig)

  return (
    <div
      role="group"
      aria-label={name}
      className="@container flex size-full min-h-0 flex-col font-mono text-xs"
    >
      <div className={cn(COLUMNS, "pb-1 text-muted")} aria-hidden>
        <span />
        <span className="flex justify-between gap-2 overflow-hidden whitespace-nowrap">
          <span className="hidden @[22rem]:inline">{labels[0]}</span>
          {labels.length > 1 && (
            <span className="hidden @[34rem]:inline">{labels.at(-1)}</span>
          )}
        </span>
        <span className="text-right">latest</span>
        <span className={CHANGE_CELL}>change</span>
      </div>
      <div
        ref={ref}
        className={cn(
          "min-h-0 flex-1",
          showsAll ? "overflow-y-auto" : "overflow-hidden"
        )}
      >
        <ul className={cn("flex flex-col", !showsAll && "h-full")}>
          {lanes.slice(0, fitting).map((lane) => (
            <li
              key={lane.config}
              className={cn(
                "flex border-t border-line",
                showsAll ? "h-11 shrink-0" : "max-h-16 min-h-0 flex-1"
              )}
            >
              <LaneButton
                lane={lane}
                count={points.length}
                top={top}
                measure={measure}
                onOpen={(button) => {
                  originRef.current = button
                  setOpenConfig(lane.config)
                  setIsOpen(true)
                }}
              />
            </li>
          ))}
          {left > 0 && (
            <li className="border-t border-line pt-1">
              <button
                type="button"
                onClick={onShowAll}
                disabled={!onShowAll}
                className="rounded-sm text-muted outline-ring focus-visible:outline-2 enabled:cursor-pointer enabled:hover:text-text"
              >
                {left} more {left === 1 ? "config" : "configs"}
              </button>
            </li>
          )}
        </ul>
      </div>
      {openLane && (
        <LaneDialog
          open={isOpen}
          onOpenChange={setIsOpen}
          originRef={originRef}
          lane={openLane}
          points={points}
          measure={measure}
          trials={trials}
          summary={summary}
          renderConfigDialog={renderConfigDialog}
        />
      )}
    </div>
  )
}

const NO_VALUE: Record<string, string> = {
  "pass rate": "not graded",
  "average cost": "no cost",
}

function LaneButton({
  lane,
  count,
  top,
  measure,
  onOpen,
}: {
  lane: Lane
  /** The batches across. */
  count: number
  top: number
  measure: Measure
  onOpen: (button: HTMLButtonElement) => void
}) {
  const palette = usePalette()
  const { config, color, shape, warnings } = lane
  const latest = latestOf(lane)
  const figure = latest === null ? "?" : measure.format(latest)
  const unknown = NO_VALUE[measure.name] ?? "no value"
  const warning = warnings
    .map(({ reason, count }) => `${count} ${reasonText(reason)}`)
    .join(". ")
  return (
    <button
      type="button"
      aria-label={`${config}, ${latest === null ? unknown : figure}, open larger`}
      aria-description={warning || undefined}
      disabled={latest === null}
      onClick={(event) => onOpen(event.currentTarget)}
      className={cn(
        COLUMNS,
        "min-w-0 flex-1 rounded-sm text-left outline-ring focus-visible:outline-2 focus-visible:-outline-offset-2 enabled:cursor-pointer enabled:hover:bg-raised",
        color === "accent" && "text-accent"
      )}
    >
      <span className="flex min-w-0 items-center gap-2" title={config}>
        <svg width={10} height={10} viewBox="-5 -5 10 10" className="shrink-0">
          <ShapePath shape={shape} size={48} fill={rgb(palette[color].fill)} />
        </svg>
        <span className="truncate">{config}</span>
      </span>
      <LanePlot lane={lane} count={count} top={top} />
      <span
        className={cn(
          "text-right",
          latest === null ? "text-muted" : "text-sm tabular-nums"
        )}
        title={latest === null ? unknown : undefined}
      >
        {/* The change column is gone on a narrow tile; its mark is not. */}
        {warning && (
          <TriangleAlert
            className="mr-1 inline size-3 text-undecided @[22rem]:hidden"
            aria-hidden
          />
        )}
        {figure}
      </span>
      <span className={cn(CHANGE_CELL, "text-muted")} title={warning}>
        {warning && (
          <TriangleAlert className="size-3 text-undecided" aria-hidden />
        )}
        {latest !== null && (laneChange(lane, measure) ?? "once")}
      </span>
    </button>
  )
}

function LanePlot({
  lane: { stops, color, shape },
  count,
  top,
}: {
  lane: Lane
  count: number
  top: number
}) {
  const { ref, size } = useChartDimensions<HTMLSpanElement>()
  const palette = usePalette()
  const { width, height } = size
  const floor = height - EDGE
  const points = useMemo(
    () =>
      stops.map(({ index, value }) => ({
        x:
          count > 1
            ? EDGE + (index / (count - 1)) * (width - 2 * EDGE)
            : width / 2,
        y: floor - (value / top) * (floor - EDGE),
      })),
    [stops, count, top, width, floor]
  )
  return (
    <span ref={ref} aria-hidden className="relative block h-full min-w-0">
      {width > 0 && height > 0 && (
        <>
          <DitherArea
            points={points}
            width={width}
            height={height}
            floor={floor}
            color={color}
          />
          <svg width={width} height={height} className="absolute inset-0">
            <line x2={width} y1={floor} y2={floor} className="stroke-line" />
            {points.map(({ x, y }) => (
              <ShapePath
                key={x}
                shape={shape}
                size={36}
                transform={`translate(${x},${y})`}
                fill={rgb(palette[color].fill)}
              />
            ))}
          </svg>
        </>
      )}
    </span>
  )
}
