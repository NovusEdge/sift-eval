import {
  symbol,
  symbolCircle,
  symbolCross,
  symbolDiamond,
  symbolSquare,
  symbolTriangle,
} from "d3-shape"
import type { SVGProps } from "react"

import type { ChartSeries } from "./PassRateLine"

const SYMBOLS = {
  circle: symbolCircle,
  square: symbolSquare,
  triangle: symbolTriangle,
  diamond: symbolDiamond,
  cross: symbolCross,
}

/**
 * A series' shape as an SVG path around (0, 0). `size` is its area in px², which keeps the
 * five shapes the same weight.
 */
export function ShapePath({
  shape = "circle",
  size,
  ...props
}: SVGProps<SVGPathElement> & { shape: ChartSeries["shape"]; size: number }) {
  return <path d={symbol(SYMBOLS[shape], size)() ?? undefined} {...props} />
}

/** A series' line and shape, to put beside its name. */
export function SeriesSwatch({
  shape,
  isDotted,
  color,
}: {
  shape: ChartSeries["shape"]
  isDotted?: boolean
  /** A CSS colour. */
  color: string
}) {
  return (
    <svg
      width={18}
      height={14}
      viewBox="-9 -7 18 14"
      className="shrink-0"
      aria-hidden
    >
      {/* The colour is on each mark, not inherited: a highlighted combobox item sets the text
          colour of every descendant. */}
      <line
        x1={-9}
        x2={9}
        y1={0}
        y2={0}
        stroke={color}
        strokeWidth={2}
        strokeDasharray={isDotted ? "2 2" : undefined}
      />
      <ShapePath shape={shape} size={40} fill={color} />
    </svg>
  )
}
