import { scaleLinear } from "d3-scale"

import { rgb, usePalette } from "@/components/dither-kit/palette"
import { useChartDimensions } from "@/components/dither-kit/use-chart-dimensions"
import { type Currency, formatCost } from "@/lib/data/cost"

import { formatPercent } from "../format"
import type { ChartSeries } from "./PassRateLine"

export type ScatterDot = Pick<ChartSeries, "config" | "color"> & {
  /** The pass rate, up the y axis from 0 to 1. */
  rate: number
  /** Average dollars for one trial, along the x axis from 0. */
  costUsd: number
}

// Room for the largest dot at the edges of the plot.
const INSET = 10
const LABEL_GAP = 14

/** Pass rate against cost, one dot per config. dither-kit has no scatter chart. */
export function ScatterDots({
  dots,
  currency,
}: {
  dots: ScatterDot[]
  currency: Currency
}) {
  const { ref, size } = useChartDimensions<HTMLDivElement>()
  const palette = usePalette()
  const highestCost = Math.max(...dots.map((dot) => dot.costUsd)) || 1
  const x = scaleLinear([0, highestCost], [INSET, size.width - INSET])
  const y = scaleLinear([0, 1], [size.height - INSET, INSET])
  const describe = ({ config, rate, costUsd }: ScatterDot) =>
    `${config}: ${formatPercent(rate)} at ${formatCost(costUsd, currency)}`

  return (
    <div ref={ref} className="relative size-full min-h-0">
      <svg
        width={size.width}
        height={size.height}
        role="img"
        aria-label={`Pass rate against cost. ${dots.map(describe).join(", ")}`}
        className="absolute inset-0"
      >
        <path
          d={`M0.5 0V${size.height - 0.5}H${size.width}`}
          fill="none"
          className="stroke-line"
        />
        {dots.map((dot) => {
          const isLead = dot.color === "accent"
          const isRightHalf = x(dot.costUsd) > size.width / 2
          return (
            <g
              key={dot.config}
              transform={`translate(${x(dot.costUsd)},${y(dot.rate)})`}
            >
              <title>{describe(dot)}</title>
              <circle r={isLead ? 9 : 7} fill={rgb(palette[dot.color].fill)} />
              <text
                x={isRightHalf ? -LABEL_GAP : LABEL_GAP}
                textAnchor={isRightHalf ? "end" : "start"}
                dominantBaseline="central"
                className={`font-mono text-xs ${isLead ? "fill-text" : "fill-muted"}`}
              >
                {dot.config}
              </text>
            </g>
          )
        })}
      </svg>
    </div>
  )
}
