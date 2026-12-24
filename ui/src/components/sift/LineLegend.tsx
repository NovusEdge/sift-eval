import { rgb, usePalette } from "@/components/dither-kit/palette"
import { cn } from "@/lib/utils"

import { type ChartSeries, MOST_NAMED_LINES } from "./charts/PassRateLine"
import { SeriesSwatch } from "./charts/SeriesShape"

/**
 * Names the lines of a chart: up to `limit`, which is what a tile draws in colour, and a
 * count of the rest.
 */
export function LineLegend({
  series,
  limit = MOST_NAMED_LINES,
  className,
}: {
  series: ChartSeries[]
  limit?: number
  className?: string
}) {
  const palette = usePalette()
  const named = series.slice(0, limit)
  const unnamed = series.slice(limit)
  return (
    <ul
      className={cn(
        "flex flex-wrap gap-x-5 gap-y-1 font-mono text-xs text-muted",
        className
      )}
    >
      {named.map(({ config, color, isDotted, shape }) => (
        <li
          key={config}
          className={cn(
            "flex items-center gap-1.5",
            color === "accent" && "text-accent"
          )}
        >
          <SeriesSwatch
            shape={shape}
            isDotted={isDotted}
            color={rgb(palette[color].fill)}
          />
          {config}
        </li>
      ))}
      {unnamed.length > 0 && (
        <li title={unnamed.map(({ config }) => config).join(", ")}>
          + {unnamed.length} more
        </li>
      )}
    </ul>
  )
}
