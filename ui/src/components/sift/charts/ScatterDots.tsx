import { scaleLinear } from "d3-scale"
import { useState } from "react"

import { rgb, usePalette } from "@/components/dither-kit/palette"
import { useChartDimensions } from "@/components/dither-kit/use-chart-dimensions"
import { cn } from "@/lib/utils"

import { type Measure, PASS_RATE } from "./measure"
import type { ChartSeries } from "./PassRateLine"
import { placeLabels } from "./placeLabels"
import { Readout } from "./Readout"

export type ScatterDot = Pick<ChartSeries, "config" | "color"> & {
  /** In the units of `xMeasure`; for a cost, dollars. */
  x: number
  /** In the units of `yMeasure`. */
  y: number
  trials: number
}

// Room for the largest dot at the edges of the plot.
const INSET = 10
// Geist Mono's advance is 0.6em, and the labels are 12px.
const LABEL_CHARACTER_WIDTH = 7.2
const TARGET_SIZE = 24

/** Two measures against each other, one dot per config. dither-kit has no scatter chart. */
export function ScatterDots({
  dots,
  xMeasure,
  yMeasure = PASS_RATE,
  hasAxes = false,
  onDotClick,
}: {
  dots: ScatterDot[]
  xMeasure: Measure
  yMeasure?: Measure
  hasAxes?: boolean
  /** `key` is the dot's `config`. */
  onDotClick?: (key: string) => void
}) {
  const { ref, size } = useChartDimensions<HTMLDivElement>()
  const palette = usePalette()
  // Apart, so that the pointer leaving a dot keeps the readout of one still in focus.
  const [hoveredConfig, setHoveredConfig] = useState<string | null>(null)
  const [focusedConfig, setFocusedConfig] = useState<string | null>(null)

  const margins = hasAxes
    ? { top: 28, right: 24, bottom: 48, left: 56 }
    : { top: 0, right: 0, bottom: 1, left: 1 }
  const axisX = margins.left
  const plotRight = size.width - margins.right
  const axisY = Math.max(size.height - margins.bottom, margins.top)
  const xScale = scaleLinear(
    domainOf(
      xMeasure,
      dots.map((dot) => dot.x)
    ),
    [axisX + INSET, plotRight - INSET]
  )
  const yScale = scaleLinear(
    domainOf(
      yMeasure,
      dots.map((dot) => dot.y)
    ),
    [axisY - INSET, margins.top + INSET]
  )
  const labels = placeLabels(
    dots.map(({ config, x, y }) => ({
      x: xScale(x),
      y: yScale(y),
      labelWidth: config.length * LABEL_CHARACTER_WIDTH,
    })),
    { left: axisX, right: plotRight, bottom: axisY }
  )
  const active =
    dots.find(({ config }) => config === hoveredConfig) ??
    dots.find(({ config }) => config === focusedConfig)

  return (
    <div
      ref={ref}
      role="group"
      aria-label={`${yMeasure.name} against ${xMeasure.name}`}
      className="relative size-full min-h-0"
    >
      <svg
        width={size.width}
        height={size.height}
        aria-hidden
        className="absolute inset-0 fill-muted font-mono text-xs"
      >
        {hasAxes && (
          <>
            {yScale.ticks(5).map((tick) => (
              <g key={tick} transform={`translate(0,${yScale(tick)})`}>
                <path d={`M${axisX} 0H${plotRight}`} className="stroke-line" />
                <text x={axisX - 8} textAnchor="end" dominantBaseline="central">
                  {yMeasure.format(tick)}
                </text>
              </g>
            ))}
            {xScale.ticks(6).map((tick) => (
              <text
                key={tick}
                x={xScale(tick)}
                y={axisY + 18}
                textAnchor="middle"
              >
                {xMeasure.format(tick)}
              </text>
            ))}
            <text x={axisX} y={12}>
              {yMeasure.name}
            </text>
            <text x={plotRight} y={size.height - 4} textAnchor="end">
              {xMeasure.name}
            </text>
          </>
        )}
        <path
          d={`M${axisX - 0.5} ${margins.top}V${axisY + 0.5}H${plotRight}`}
          fill="none"
          className="stroke-line"
        />
        {dots.map(({ config, color, x, y }) => (
          <circle
            key={config}
            cx={xScale(x)}
            cy={yScale(y)}
            r={color === "accent" ? 9 : 7}
            fill={rgb(palette[color].fill)}
          />
        ))}
        {/* After every dot, so that none hides a label. */}
        {dots.map(({ config, color }, i) => (
          <text
            key={config}
            x={labels[i].x}
            y={labels[i].y}
            textAnchor={labels[i].isLeftOfDot ? "end" : "start"}
            dominantBaseline="central"
            // In a tight cluster a label can be nearer to another config's dot.
            fill={rgb(palette[color].fill)}
          >
            {shortenTo(labels[i].width, config)}
          </text>
        ))}
      </svg>
      {dots.map(({ config, x, y, trials }) => {
        const values = `${yMeasure.name} ${yMeasure.format(y)}, ${xMeasure.name} ${xMeasure.format(x)}, ${trials} trials`
        const target = {
          // Move and not enter, so that a pointer already on the dot can take over again.
          onPointerMove: () => setHoveredConfig(config),
          onPointerLeave: () => setHoveredConfig(null),
          onFocus: () => {
            setFocusedConfig(config)
            // Otherwise a resting pointer hides where the keyboard went.
            setHoveredConfig(null)
          },
          onBlur: () => setFocusedConfig(null),
          className:
            "absolute -translate-x-1/2 -translate-y-1/2 rounded-full outline-ring focus-visible:outline-2",
          style: {
            left: xScale(x),
            top: yScale(y),
            width: TARGET_SIZE,
            height: TARGET_SIZE,
          },
        }
        if (!onDotClick) {
          return (
            <span
              key={config}
              role="img"
              tabIndex={0}
              title={config}
              aria-label={`${config}: ${values}`}
              {...target}
            />
          )
        }
        return (
          <button
            key={config}
            type="button"
            title={`Open the ${config} trials`}
            aria-label={`Open the ${config} trials: ${values}`}
            onClick={() => onDotClick(config)}
            {...target}
            className={cn(target.className, "cursor-pointer")}
          />
        )
      })}
      {active && (
        <Readout
          x={xScale(active.x)}
          width={size.width}
          // Clear of the dot's label, which is on the same side.
          vertical={
            yScale(active.y) > size.height / 2
              ? { bottom: size.height - yScale(active.y) + TARGET_SIZE / 2 }
              : { top: yScale(active.y) + TARGET_SIZE / 2 }
          }
          // Not 1fr: the config's name spans both columns, and a span over a flexible one
          // does not widen the panel.
          className="grid-cols-[auto_auto]"
        >
          <span
            className="col-span-2"
            style={{ color: rgb(palette[active.color].fill) }}
          >
            {active.config}
          </span>
          <span className="text-muted">{yMeasure.name}</span>
          <span className="text-right">{yMeasure.format(active.y)}</span>
          <span className="text-muted">{xMeasure.name}</span>
          <span className="text-right">{xMeasure.format(active.x)}</span>
          <span className="text-muted">trials</span>
          <span className="text-right">{active.trials}</span>
        </Readout>
      )}
    </div>
  )
}

/** SVG text has no ellipsis of its own. */
function shortenTo(width: number, label: string): string {
  // Rounded, since subtracting pixel positions can leave a label a hair short of its width.
  const room = Math.floor(width / LABEL_CHARACTER_WIDTH + 0.01)
  if (label.length <= room) return label
  return `${label.slice(0, Math.max(room - 1, 0))}…`
}

/** Zero to one for a share, else zero to a round number above the largest value. */
function domainOf(measure: Measure, values: number[]): number[] {
  if (measure.isShare) return [0, 1]
  const largest = Math.max(0, ...values) || 1
  return scaleLinear([0, largest], [0, 1]).nice().domain()
}
