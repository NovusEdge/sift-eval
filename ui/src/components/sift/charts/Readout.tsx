import type { ReactNode } from "react"

import { cn } from "@/lib/utils"

const GAP = 16
const WINDOW_MARGIN = 8

/** A panel taller than the window keeps its top, where the heading is. */
function moveIntoWindow(panel: HTMLElement | null) {
  if (!panel) return
  // Strict mode calls this twice, and the second time would measure the moved panel.
  panel.style.translate = ""
  const { top, bottom } = panel.getBoundingClientRect()
  const upToFit = Math.min(window.innerHeight - WINDOW_MARGIN - bottom, 0)
  const shift = Math.max(upToFit, WINDOW_MARGIN - top)
  panel.style.translate = `0 ${shift}px`
}

/** The floating panel beside a hovered point, on the side of it that has more room. */
export function Readout({
  x,
  width,
  vertical,
  staysInside = false,
  className,
  children,
}: {
  /** Where the point is, in px from the left of a box `width` px wide. */
  x: number
  width: number
  vertical: { top: number } | { bottom: number }
  /**
   * Moves over the point where the side has too little room, gets no wider than the box and
   * stays in the window. For a panel that is above or below its point, with text that can
   * wrap. Give it a `key` for each point: it finds its place in the window once.
   */
  staysInside?: boolean
  className?: string
  children: ReactNode
}) {
  const isLeftOfPoint = x > width / 2
  const distance = isLeftOfPoint ? width - x + GAP : x + GAP
  const panelClass = cn(
    "pointer-events-none grid gap-x-4 gap-y-1 rounded-sm border border-line bg-raised px-4 py-3 font-mono text-sm whitespace-nowrap",
    className
  )
  if (staysInside) {
    return (
      <div
        className={cn(
          "pointer-events-none absolute inset-x-0 z-10 flex",
          isLeftOfPoint && "flex-row-reverse"
        )}
        style={vertical}
      >
        {/* Holds the distance to the point, and gives way when the panel needs the room. */}
        <span className="min-w-0 shrink" style={{ flexBasis: distance }} />
        <div
          ref={moveIntoWindow}
          className={cn(panelClass, "max-w-full shrink-0")}
        >
          {children}
        </div>
      </div>
    )
  }
  return (
    <div
      className={cn("absolute z-10", panelClass)}
      style={{
        ...vertical,
        ...(isLeftOfPoint ? { right: distance } : { left: distance }),
      }}
    >
      {children}
    </div>
  )
}
