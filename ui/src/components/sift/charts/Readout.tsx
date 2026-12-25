import { type ReactNode, useLayoutEffect, useRef } from "react"

import { cn } from "@/lib/utils"

import { readoutLeft } from "./readoutLeft"

const EDGE_MARGIN = 8

/** What a panel must not leave sideways. The sidebar covers what is left of `<main>`. */
function pageArea(panel: HTMLElement) {
  const page = panel.closest("main, [role=dialog]")?.getBoundingClientRect()
  return {
    left: Math.max(page?.left ?? 0, 0) + EDGE_MARGIN,
    right: Math.min(page?.right ?? Infinity, window.innerWidth) - EDGE_MARGIN,
  }
}

/** A panel taller than the window keeps its top, where the heading is. */
function shiftIntoWindow({ top, bottom }: DOMRect) {
  const upToFit = Math.min(window.innerHeight - EDGE_MARGIN - bottom, 0)
  return Math.max(upToFit, EDGE_MARGIN - top)
}

/**
 * The floating panel beside a hovered point, on the side of it that has more room. It stays in
 * the window and clear of the sidebar, and changes sides for that.
 */
export function Readout({
  x,
  width,
  vertical,
  staysInChart = false,
  className,
  children,
}: {
  /** Where the point is, in px from the left of a box `width` px wide. */
  x: number
  width: number
  vertical: { top: number } | { bottom: number }
  /**
   * Gets no wider than the box, and lies over the point where the box has too little room. For
   * a panel that is above or below its point, with text that can wrap.
   */
  staysInChart?: boolean
  className?: string
  children: ReactNode
}) {
  const panelRef = useRef<HTMLDivElement>(null)

  // On every render, because the size depends on the children.
  useLayoutEffect(() => {
    const panel = panelRef.current
    if (!panel) return
    // Without these the panel is at the left edge of the box, at its full width.
    panel.style.translate = ""
    panel.style.maxWidth = ""
    const boxLeft = panel.getBoundingClientRect().left
    const area = staysInChart
      ? { left: boxLeft, right: boxLeft + width }
      : pageArea(panel)
    panel.style.maxWidth = `${area.right - area.left}px`

    const placed = panel.getBoundingClientRect()
    const left = readoutLeft({
      pointX: boxLeft + x,
      panelWidth: placed.width,
      prefersLeft: x > width / 2,
      area,
    })
    panel.style.translate = `${left - boxLeft}px ${shiftIntoWindow(placed)}px`
  })

  return (
    <div
      ref={panelRef}
      className={cn(
        "pointer-events-none absolute left-0 z-10 grid w-max gap-x-4 gap-y-1 rounded-lg border border-line bg-raised px-4 py-3 font-mono text-sm whitespace-nowrap",
        className
      )}
      style={vertical}
    >
      {children}
    </div>
  )
}
