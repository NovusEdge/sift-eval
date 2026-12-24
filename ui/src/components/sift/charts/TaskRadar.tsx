import { useMemo } from "react"

import type { ChartConfig } from "@/components/dither-kit/chart-context"
import { rgb } from "@/components/dither-kit/palette"
import { polarX, polarY } from "@/components/dither-kit/polar"
import { usePolarChart } from "@/components/dither-kit/polar-context"
import { Radar } from "@/components/dither-kit/radar"
import { RadarChart } from "@/components/dither-kit/radar-chart"
import { formatPercent } from "@/components/sift/format"
import { cn } from "@/lib/utils"

import type { ChartSeries } from "./PassRateLine"
import type { RadarSpoke } from "./radarData"
import { Readout } from "./Readout"
import { SeriesSwatch, ShapePath } from "./SeriesShape"
import { useMarkNavigation } from "./useMarkNavigation"

/** The space keeps the spoke's name apart from every config slug. */
const TASK_KEY = " task"
/** Room beside the circle for task names, which are cut off with an ellipsis. */
const MARGINS = { top: 18, right: 72, bottom: 18, left: 72 }
/** From the circle to a task's name, the same as the kit's own labels. */
const LABEL_GAP = 10
/** Between the shapes of configs that have the same rate on a spoke. */
const SHAPE_SPREAD = 9

/**
 * Each config's pass rate on each task, one dithered polygon per config. `series` and every
 * spoke's tallies are in the same order.
 */
export function TaskRadar({
  spokes,
  series,
  onTaskOpen,
}: {
  spokes: RadarSpoke[]
  series: ChartSeries[]
  onTaskOpen?: (task: string) => void
}) {
  const rows = JSON.stringify(
    spokes.map(({ task, tallies }) => ({
      [TASK_KEY]: task,
      ...Object.fromEntries(
        series.map(({ config }, index) => [
          config,
          tallies[index].passed / tallies[index].graded,
        ])
      ),
    }))
  )
  // By its text, because the chart plays its entrance again for every new array.
  const data = useMemo<Record<string, string | number>[]>(
    () => JSON.parse(rows),
    [rows]
  )
  const config: ChartConfig = Object.fromEntries(
    series.map(({ config, color }) => [config, { label: config, color }])
  )

  return (
    <RadarChart
      data={data}
      config={config}
      nameKey={TASK_KEY}
      max={1}
      labels={false}
      margins={MARGINS}
    >
      {series.map(({ config, isDotted }) => (
        <Radar
          key={config}
          dataKey={config}
          variant={isDotted ? "dotted" : "gradient"}
        />
      ))}
      <CornerShapes series={series} />
      <Spokes spokes={spokes} series={series} onTaskOpen={onTaskOpen} />
    </RadarChart>
  )
}

/** Each config's shape on its polygon's corners; equal rates put theirs side by side. */
function CornerShapes({ series }: { series: ChartSeries[] }) {
  const { radar, data, center, outerRadius, seedOf } = usePolarChart()
  if (!radar) return null
  return radar.axes.map(({ label, angle }, index) => {
    const rates = series.map(({ config }) => Number(data[index]?.[config]))
    return (
      <g key={label}>
        {series.map(({ config, shape }, own) => {
          const sharing = rates.filter((rate) => rate === rates[own]).length
          const before = rates.slice(0, own).filter((r) => r === rates[own])
          const aside = (before.length - (sharing - 1) / 2) * SHAPE_SPREAD
          const radius = rates[own] * outerRadius
          const x = polarX(center.x, radius, angle) - Math.sin(angle) * aside
          const y = polarY(center.y, radius, angle) + Math.cos(angle) * aside
          return (
            <ShapePath
              key={config}
              shape={shape}
              size={44}
              transform={`translate(${x},${y})`}
              fill={rgb(seedOf(config).fill)}
              strokeWidth={1}
              className="stroke-surface"
            />
          )
        })}
      </g>
    )
  })
}

/** The task names, which take the keyboard, and the readout of the spoke pointed at. */
function Spokes({
  spokes,
  series,
  onTaskOpen,
}: {
  spokes: RadarSpoke[]
  series: ChartSeries[]
  onTaskOpen?: (task: string) => void
}) {
  const chart = usePolarChart()
  const { radar, center, outerRadius, margins, plot } = chart
  const { hoverIndex, setHoverIndex, seedOf, ready } = chart
  const tasks = spokes.map(({ task }) => task)
  const { tabIndexOf, navigationProps } = useMarkNavigation(
    tasks,
    (task, key) => {
      const step = {
        ArrowRight: 1,
        ArrowDown: 1,
        ArrowLeft: -1,
        ArrowUp: -1,
      }[key]
      if (!step) return null
      return tasks[(tasks.indexOf(task) + step + tasks.length) % tasks.length]
    }
  )
  if (!ready || !radar) return null

  const width = margins.left + plot.width + margins.right
  const height = margins.top + plot.height + margins.bottom
  const middle = { x: margins.left + center.x, y: margins.top + center.y }
  const active = hoverIndex === null ? undefined : spokes[hoverIndex]
  const tip =
    hoverIndex === null || !active
      ? null
      : {
          x: polarX(middle.x, outerRadius, radar.axes[hoverIndex].angle),
          y: polarY(middle.y, outerRadius, radar.axes[hoverIndex].angle),
        }

  return (
    <>
      {/* For the pointer, which picks the nearest spoke; the names are for the keyboard. */}
      {onTaskOpen && (
        <div
          aria-hidden
          onClick={() => active && onTaskOpen(active.task)}
          className="absolute -translate-x-1/2 -translate-y-1/2 cursor-pointer rounded-full"
          style={{
            left: middle.x,
            top: middle.y,
            width: 2 * outerRadius,
            height: 2 * outerRadius,
          }}
        />
      )}
      <div {...navigationProps}>
        {radar.axes.map(({ angle }, index) => {
          const { task, tallies } = spokes[index]
          const x = polarX(middle.x, outerRadius + LABEL_GAP, angle)
          const y = polarY(middle.y, outerRadius + LABEL_GAP, angle)
          const side =
            Math.abs(Math.cos(angle)) < 0.3
              ? "middle"
              : Math.cos(angle) > 0
                ? "right"
                : "left"
          const place = {
            middle: { left: x, maxWidth: 2 * Math.min(x, width - x) },
            right: { left: x, maxWidth: width - x },
            left: { right: width - x, maxWidth: x },
          }[side]
          const rates = series.map(
            ({ config }, own) => `${config} ${inWords(tallies[own])}`
          )
          return (
            <span key={task} data-mark-id={task}>
              <button
                type="button"
                title={task}
                aria-label={`${task}: ${rates.join("; ")}${onTaskOpen ? ". Open its trials" : ""}`}
                tabIndex={tabIndexOf(task)}
                onClick={() => onTaskOpen?.(task)}
                onFocus={() => setHoverIndex(index)}
                onBlur={() => setHoverIndex(null)}
                className={cn(
                  "absolute w-max -translate-y-1/2 truncate rounded-sm font-mono text-[10px] leading-4 text-muted outline-ring hover:text-text focus-visible:outline-2",
                  side === "middle" && "-translate-x-1/2",
                  onTaskOpen && "cursor-pointer",
                  hoverIndex === index && "text-text"
                )}
                style={{ top: y, ...place }}
              >
                {task}
              </button>
            </span>
          )
        })}
      </div>
      {active && tip && (
        <Readout
          x={tip.x}
          width={width}
          vertical={
            tip.y > middle.y
              ? { bottom: height - tip.y + 8 }
              : { top: tip.y + 8 }
          }
          className="grid-cols-[1fr_auto_auto]"
        >
          <span className="col-span-3 text-xs text-muted">{active.task}</span>
          {series.map(({ config, shape, isDotted }, own) => {
            const color = rgb(seedOf(config).fill)
            const { passed, graded } = active.tallies[own]
            return (
              <div key={config} className="contents">
                <span className="flex items-center gap-1.5" style={{ color }}>
                  <SeriesSwatch
                    shape={shape}
                    isDotted={isDotted}
                    color={color}
                  />
                  {config}
                </span>
                <span className="text-right">
                  {formatPercent(passed / graded)}
                </span>
                <span className="text-right text-muted">
                  {passed} of {graded} passed
                </span>
              </div>
            )
          })}
        </Readout>
      )}
    </>
  )
}

Spokes.chartLayer = "dom" as const

const inWords = ({ passed, graded }: { passed: number; graded: number }) =>
  `${formatPercent(passed / graded)}, ${passed} of ${graded} passed`
