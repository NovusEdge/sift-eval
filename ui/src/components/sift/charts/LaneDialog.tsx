import { scaleLinear } from "d3-scale"
import { TriangleAlert } from "lucide-react"
import { type ReactNode, type RefObject, useMemo, useState } from "react"

import { rgb, usePalette } from "@/components/dither-kit/palette"
import { useChartDimensions } from "@/components/dither-kit/use-chart-dimensions"
import { Button } from "@/components/ui/button"
import type { TrialListItem } from "@/lib/api"
import {
  passRateRange,
  type ShakyTrials,
  shakyTrialIds,
} from "@/lib/data/passRate"
import type { SeriesPoint } from "@/lib/data/series"
import { navigate } from "@/lib/route"

import { formatDay, shorten } from "../format"
import { GrowingDialog } from "../GrowingDialog"
import { ConfigLogo } from "../ModelName"
import { reasonText } from "../reasonText"
import { DitherArea } from "./DitherArea"
import { type Lane, laneChange, latestOf } from "./lanes"
import type { ConfigDialogProps } from "./Lanes"
import type { Measure } from "./measure"
import { ShapePath } from "./SeriesShape"

/** Room around the plot: the y axis, the values over the points, and three lines below. */
const MARGINS = { top: 28, right: 32, bottom: 52, left: 64 }
/** A batch's column of labels, in px. */
const LABEL_WIDTH = 58
const NAME_CHARACTERS = 8

/** One lane at full size, grown out of it. */
export function LaneDialog({
  open,
  onOpenChange,
  originRef,
  renderConfigDialog,
  ...chart
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  originRef: RefObject<Element | null>
  renderConfigDialog?: (props: ConfigDialogProps) => ReactNode
} & ChartProps) {
  const { lane, measure, trials } = chart
  // State, not a ref: the render prop is handed it while rendering.
  const [link, setLink] = useState<HTMLButtonElement | null>(null)
  const linkRef = useMemo(() => ({ current: link }), [link])
  const [isConfigOpen, setIsConfigOpen] = useState(false)
  const latest = latestOf(lane)
  const change = laneChange(lane, measure)
  const changed = lane.stops.filter(({ taskChange }) => taskChange)
  const labels = batchNames(chart.points)

  return (
    <GrowingDialog
      open={open}
      onOpenChange={onOpenChange}
      originRef={originRef}
      title={lane.config}
      titleMark={<ConfigLogo config={lane.config} trials={trials} />}
      controls={
        <>
          <p className="font-mono">
            <span className="text-2xl">
              {latest !== null && measure.format(latest)}
            </span>{" "}
            <span className="text-muted">
              {change === null ? "one batch" : `${change} vs previous`}
            </span>
          </p>
          {renderConfigDialog && (
            <Button
              ref={setLink}
              variant="secondary"
              onClick={() => setIsConfigOpen(true)}
            >
              Open config
            </Button>
          )}
        </>
      }
    >
      <div className="min-h-0 flex-1">
        <LaneChart {...chart} />
      </div>
      {changed.length > 0 && (
        <ul
          aria-label="Batches that ran different tasks"
          className="flex max-h-24 flex-col gap-1 overflow-y-auto font-mono text-xs text-muted"
        >
          {changed.map(({ batchId, index, taskChange }) => (
            <li key={batchId} className="flex items-center gap-2">
              <TriangleAlert className="size-3 text-undecided" aria-hidden />
              {labels[index]}: {taskChange!.count}{" "}
              {reasonText(taskChange!.reason)}
            </li>
          ))}
        </ul>
      )}
      {renderConfigDialog?.({
        config: lane.config,
        open: isConfigOpen,
        onOpenChange: setIsConfigOpen,
        originRef: linkRef,
      })}
    </GrowingDialog>
  )
}

type ChartProps = {
  lane: Lane
  points: SeriesPoint[]
  measure: Measure
  trials: TrialListItem[]
  summary: ShakyTrials
}

const clockTime = (startedAt: string) =>
  startedAt.slice("YYYY-MM-DDT".length, "YYYY-MM-DDTHH:MM".length)

const batchNames = (points: SeriesPoint[]) =>
  points.map(({ name, startedAt }) => {
    const when = `${formatDay(startedAt)}, ${clockTime(startedAt)}`
    return name ? `${name}, ${when}` : when
  })

function LaneChart({ lane, points, measure, summary }: ChartProps) {
  const { ref, size } = useChartDimensions<HTMLDivElement>()
  const palette = usePalette()
  const color = rgb(palette[lane.color].fill)
  const width = size.width - MARGINS.left - MARGINS.right
  // A line for names, above the other three, only where a batch has one.
  const nameRow = points.some(({ name }) => name) ? 15 : 0
  const floor = size.height - MARGINS.bottom - nameRow
  const highest = Math.max(0, ...lane.stops.map(({ value }) => value))
  const top = measure.isShare ? 1 : highest * 1.15 || 1
  const y = (value: number) =>
    floor - (value / top) * Math.max(floor - MARGINS.top, 0)
  const x = (index: number) =>
    MARGINS.left +
    (points.length > 1 ? (index / (points.length - 1)) * width : width / 2)

  const marks = useMemo(() => {
    const shaky = shakyTrialIds(summary)
    return lane.stops.map((stop) => ({
      ...stop,
      // Only a pass rate has a range that shaky trials could move it in.
      range:
        measure.name === "pass rate" ? passRateRange(stop.trials, shaky) : null,
      tasks: new Set(stop.trials.map((trial) => trial.task)).size,
    }))
  }, [lane, summary, measure])
  const area = marks.map(({ index, value }) => ({ x: x(index), y: y(value) }))
  const spacing = width / Math.max(points.length - 1, 1)
  const labelEvery = Math.max(1, Math.ceil(LABEL_WIDTH / spacing))
  const ticks = scaleLinear().domain([0, top]).ticks(4)

  return (
    <div ref={ref} className="relative size-full font-mono text-xs">
      {size.width > 0 && size.height > 0 && (
        <>
          <DitherArea
            points={area}
            width={size.width}
            height={size.height}
            floor={floor}
            color={lane.color}
            // At this size the gradient's solid floor would outweigh the values above it.
            className="opacity-50"
          />
          <svg
            width={size.width}
            height={size.height}
            className="absolute inset-0 overflow-visible"
            aria-hidden
          >
            {ticks.map((tick) => (
              <g key={tick} transform={`translate(0,${y(tick)})`}>
                <line
                  x1={MARGINS.left}
                  x2={MARGINS.left + width}
                  className="stroke-line"
                />
                <text
                  x={MARGINS.left - 10}
                  y={4}
                  textAnchor="end"
                  className="fill-muted"
                >
                  {measure.format(tick)}
                </text>
              </g>
            ))}
            {points.map(({ batchId, name, startedAt }, index) => {
              const mark = marks.find((m) => m.index === index)
              if (index % labelEvery !== 0 && !mark) return null
              const isNewDay =
                index === 0 ||
                formatDay(points[index - 1].startedAt) !== formatDay(startedAt)
              return (
                <g
                  key={batchId}
                  transform={`translate(${x(index)},${floor})`}
                  textAnchor="middle"
                >
                  <line y2={4} className="stroke-line" />
                  {name && (
                    <text y={18} className="fill-text">
                      <title>{name}</title>
                      {shorten(name, NAME_CHARACTERS)}
                    </text>
                  )}
                  <text
                    y={18 + nameRow}
                    className={mark && !name ? "fill-text" : "fill-muted"}
                  >
                    {clockTime(startedAt)}
                  </text>
                  {mark && (
                    <text y={33 + nameRow} className="fill-muted">
                      {mark.tasks} {mark.tasks === 1 ? "task" : "tasks"}
                    </text>
                  )}
                  {isNewDay && (
                    <text y={48 + nameRow} className="fill-muted">
                      {formatDay(startedAt)}
                    </text>
                  )}
                </g>
              )
            })}
            <path
              d={area.map((p, i) => `${i ? "L" : "M"}${p.x},${p.y}`).join("")}
              fill="none"
              stroke={color}
              strokeWidth={2}
            />
            {marks.map(({ batchId, index, value, range }) => (
              <g key={batchId}>
                {range && range.high > range.low && (
                  <path
                    d={`M${x(index) - 5},${y(range.high)}h10m-5,0V${y(range.low)}m-5,0h10`}
                    fill="none"
                    stroke={color}
                  />
                )}
                <ShapePath
                  shape={lane.shape}
                  size={90}
                  transform={`translate(${x(index)},${y(value)})`}
                  fill={color}
                />
                <text
                  x={x(index)}
                  y={y(range?.high ?? value) - 10}
                  textAnchor="middle"
                  className="fill-text stroke-surface stroke-[4px] [paint-order:stroke]"
                >
                  {measure.format(value)}
                </text>
              </g>
            ))}
          </svg>
          {marks.map(({ batchId, index, value, taskChange }, i) => {
            const before = marks[i - 1]
            const when = batchNames(points)[index]
            return (
              <div key={batchId}>
                {taskChange && (
                  <span
                    role="img"
                    aria-label={`${taskChange.count} ${reasonText(taskChange.reason)}`}
                    title={`${taskChange.count} ${reasonText(taskChange.reason)}`}
                    className="absolute -translate-x-1/2 -translate-y-1/2 rounded-sm bg-surface p-0.5"
                    style={{
                      left: (x(before.index) + x(index)) / 2,
                      top: (y(before.value) + y(value)) / 2,
                    }}
                  >
                    <TriangleAlert className="size-4 text-undecided" />
                  </span>
                )}
                <button
                  type="button"
                  title="Open these trials"
                  aria-label={`Open the trials of ${when}: ${measure.format(value)}`}
                  onClick={() =>
                    navigate("/failures", {
                      filters: { config: lane.config, batch: batchId },
                    })
                  }
                  className="absolute size-6 -translate-x-1/2 -translate-y-1/2 cursor-pointer rounded-full outline-ring focus-visible:outline-2"
                  style={{ left: x(index), top: y(value) }}
                />
              </div>
            )
          })}
        </>
      )}
    </div>
  )
}
