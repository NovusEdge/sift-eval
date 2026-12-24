import type { ReactNode } from "react"

import { cn } from "@/lib/utils"

const GAP = 16

/** The floating panel beside a hovered point, on the side of it that has more room. */
export function Readout({
  x,
  width,
  vertical,
  className,
  children,
}: {
  /** Where the point is, in px from the left of a box `width` px wide. */
  x: number
  width: number
  vertical: { top: number } | { bottom: number }
  className?: string
  children: ReactNode
}) {
  return (
    <div
      className={cn(
        "pointer-events-none absolute z-10 grid gap-x-4 gap-y-1 rounded-sm border border-line bg-raised px-4 py-3 font-mono text-sm whitespace-nowrap",
        className
      )}
      style={{
        ...vertical,
        ...(x > width / 2 ? { right: width - x + GAP } : { left: x + GAP }),
      }}
    >
      {children}
    </div>
  )
}
