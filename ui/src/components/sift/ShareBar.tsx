import type { CSSProperties } from "react"

import { Progress, type ProgressProps } from "@/components/fabricui/progress"
import { cn } from "@/lib/utils"

/** The heights index.css gives the kit's bars, and the kit's corners: 0.4 of the height. */
const PLAIN_SHAPE = {
  sm: "h-1.5 rounded-[2.4px]",
  md: "h-2 rounded-[3.2px]",
  lg: "h-3 rounded-[4.8px]",
}

/** One thin bar filled to a share of its width. Whatever surrounds it says what it shows. */
export function ShareBar({
  share,
  color,
  size = "sm",
  isPlain = false,
}: {
  /** From 0 to 1. */
  share: number
  /** Must be hex or rgb(): the bar's canvas misreads color-mix() and relative colours. */
  color: string
  size?: ProgressProps["size"]
  /** Draws the same bar without a canvas, which costs about 3 ms to mount. */
  isPlain?: boolean
}) {
  if (isPlain) {
    return (
      <div
        aria-hidden
        className={cn("overflow-hidden bg-line", PLAIN_SHAPE[size])}
      >
        <div
          className="h-full"
          style={{ width: `${share * 100}%`, background: color }}
        />
      </div>
    )
  }
  return (
    <Progress
      // The engine redraws on a new value or size, not on a new colour.
      key={color}
      value={share * 100}
      size={size}
      role="presentation"
      aria-hidden
      style={{ "--fill": color } as CSSProperties}
    />
  )
}
