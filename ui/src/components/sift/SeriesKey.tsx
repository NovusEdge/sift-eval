import { rgb, usePalette } from "@/components/dither-kit/palette"
import { cn } from "@/lib/utils"

import type { ChartSeries } from "./charts/PassRateLine"

/** A legend entry that hides and shows its series. The caller holds which are hidden. */
export function SeriesKey({
  series: { config, color, isDotted },
  isShown,
  onToggle,
}: {
  series: ChartSeries
  isShown: boolean
  onToggle: () => void
}) {
  const palette = usePalette()
  return (
    <button
      type="button"
      title={`${isShown ? "Hide" : "Show"} ${config}`}
      aria-pressed={isShown}
      onClick={onToggle}
      className={cn(
        "flex cursor-pointer items-center gap-2 rounded-sm border border-line px-2.5 py-1.5 font-mono outline-ring hover:bg-raised focus-visible:outline-2",
        !isShown && "border-dashed text-muted"
      )}
    >
      <span
        className={cn("w-3.5 border-t-[3px]", isDotted && "border-dotted")}
        style={{
          borderColor: isShown ? rgb(palette[color].fill) : "var(--color-line)",
        }}
      />
      {config}
    </button>
  )
}
