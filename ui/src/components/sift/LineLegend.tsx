import { rgb, usePalette } from "@/components/dither-kit/palette"
import { cn } from "@/lib/utils"

import {
  type ChartSeries,
  leadFirst,
  MOST_NAMED_LINES,
} from "./charts/PassRateLine"

/**
 * Names the lines of a tile's chart: the ones the chart draws in colour, and a count of the
 * rest. In a dialog `SeriesKey` names every line and also hides and shows them.
 */
export function LineLegend({
  series,
  className,
}: {
  series: ChartSeries[]
  className?: string
}) {
  const palette = usePalette()
  const inOrder = leadFirst(series)
  const named = inOrder.slice(0, MOST_NAMED_LINES)
  const unnamed = inOrder.slice(MOST_NAMED_LINES)
  return (
    <ul
      className={cn(
        "flex flex-wrap gap-x-5 gap-y-1 font-mono text-xs text-muted",
        className
      )}
    >
      {named.map(({ config, color, isDotted }) => (
        <li
          key={config}
          className={cn(
            "flex items-center gap-1.5",
            color === "accent" && "text-accent"
          )}
        >
          <span
            className={cn("w-3 border-t-2", isDotted && "border-dotted")}
            style={{ borderColor: rgb(palette[color].fill) }}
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
