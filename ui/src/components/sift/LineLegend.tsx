import { rgb, usePalette } from "@/components/dither-kit/palette"
import { cn } from "@/lib/utils"

import type { ChartSeries } from "./charts/PassRateLine"

/** Names the lines of a tile's chart. In a dialog `SeriesKey` also hides and shows them. */
export function LineLegend({
  series,
  className,
}: {
  series: ChartSeries[]
  className?: string
}) {
  const palette = usePalette()
  return (
    <ul
      className={cn(
        "flex flex-wrap gap-x-5 gap-y-1 font-mono text-xs text-muted",
        className
      )}
    >
      {series.map(({ config, color, isDotted }) => (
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
    </ul>
  )
}
