import { scaleLinear } from "d3-scale"
import { useState } from "react"

import { rgb, usePalette } from "@/components/dither-kit/palette"
import { useChartDimensions } from "@/components/dither-kit/use-chart-dimensions"

import { type Measure, PASS_RATE } from "./measure"
import type { ChartSeries } from "./PassRateLine"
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
const LABEL_GAP = 14
const FOCUS_TARGET = 24

/** Two measures against each other, one dot per config. dither-kit has no scatter chart. */
export function ScatterDots({
  dots,
  xMeasure,
  yMeasure = PASS_RATE,
  hasAxes = false,
}: {
  dots: ScatterDot[]
  xMeasure: Measure
  yMeasure?: Measure
  hasAxes?: boolean
}) {
  const { ref, size } = useChartDimensions<HTMLDivElement>()
  const palette = usePalette()
  const [activeConfig, setActiveConfig] = useState<string | null>(null)

  const margins = hasAxes
    ? { top: 28, bottom: 48, left: 56 }
    : { top: 0, bottom: 1, left: 1 }
  const axisX = margins.left
  const axisY = Math.max(size.height - margins.bottom, margins.top)
  const xScale = scaleLinear(
    domainOf(
      xMeasure,
      dots.map((dot) => dot.x)
    ),
    [axisX + INSET, size.width - INSET]
  )
  const yScale = scaleLinear(
    domainOf(
      yMeasure,
      dots.map((dot) => dot.y)
    ),
    [axisY - INSET, margins.top + INSET]
  )
  const active = dots.find(({ config }) => config === activeConfig)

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
                <path d={`M${axisX} 0H${size.width}`} className="stroke-line" />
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
            <text x={size.width} y={size.height - 4} textAnchor="end">
              {xMeasure.name}
            </text>
          </>
        )}
        <path
          d={`M${axisX - 0.5} ${margins.top}V${axisY + 0.5}H${size.width}`}
          fill="none"
          className="stroke-line"
        />
        {dots.map(({ config, color, x, y }) => {
          const isLead = color === "accent"
          const isRightHalf = xScale(x) > size.width / 2
          return (
            <g key={config} transform={`translate(${xScale(x)},${yScale(y)})`}>
              <circle r={isLead ? 9 : 7} fill={rgb(palette[color].fill)} />
              <text
                x={isRightHalf ? -LABEL_GAP : LABEL_GAP}
                textAnchor={isRightHalf ? "end" : "start"}
                dominantBaseline="central"
                className={isLead ? "fill-text" : undefined}
              >
                {config}
              </text>
            </g>
          )
        })}
      </svg>
      {dots.map(({ config, x, y, trials }) => (
        <span
          key={config}
          role="img"
          tabIndex={0}
          aria-label={`${config}: ${yMeasure.name} ${yMeasure.format(y)}, ${xMeasure.name} ${xMeasure.format(x)}, ${trials} trials`}
          onPointerEnter={() => setActiveConfig(config)}
          onPointerLeave={() => setActiveConfig(null)}
          onFocus={() => setActiveConfig(config)}
          onBlur={() => setActiveConfig(null)}
          className="absolute -translate-x-1/2 -translate-y-1/2 rounded-full outline-ring focus-visible:outline-2"
          style={{
            left: xScale(x),
            top: yScale(y),
            width: FOCUS_TARGET,
            height: FOCUS_TARGET,
          }}
        />
      ))}
      {active && (
        <Readout
          x={xScale(active.x)}
          width={size.width}
          // Clear of the dot's label, which is on the same side.
          vertical={
            yScale(active.y) > size.height / 2
              ? { bottom: size.height - yScale(active.y) + FOCUS_TARGET / 2 }
              : { top: yScale(active.y) + FOCUS_TARGET / 2 }
          }
          className="grid-cols-[1fr_auto]"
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

/** Zero to one for a share, else zero to a round number above the largest value. */
function domainOf(measure: Measure, values: number[]): number[] {
  if (measure.isShare) return [0, 1]
  const largest = Math.max(0, ...values) || 1
  return scaleLinear([0, largest], [0, 1]).nice().domain()
}
