import { useEffect, useState } from "react"

import { formatPercent } from "./format"
import { ShareBar } from "./ShareBar"

/**
 * Trials by outcome, one bar each, always in the order passed, undecided, failed. Each is
 * that outcome's share of the three together.
 */
export function SplitBar({
  passed,
  undecided,
  failed,
  range,
  isInLongList = false,
}: {
  passed: number
  undecided: number
  failed: number
  /** The pass rates shaky trials could lead to, as shares; drawn as a faint band. */
  range?: { low: number; high: number }
  /**
   * Draws the bars' canvases only while the split is on screen, and plain boxes otherwise:
   * 200 rows of canvases took two seconds to appear.
   */
  isInLongList?: boolean
}) {
  const [watch, isOnScreen] = useIsOnScreen(isInLongList)
  const isPlain = isInLongList && !isOnScreen
  const counts = `${passed} passed, ${undecided} undecided, ${failed} failed`
  const low = range && formatPercent(range.low)
  const high = range && formatPercent(range.high)
  const label =
    low === high
      ? counts
      : `${counts}. The pass rate could be ${low} to ${high}`
  const total = passed + undecided + failed || 1
  return (
    <div
      ref={watch}
      role="img"
      title={label}
      aria-label={label}
      className="relative py-0.5"
    >
      {/* 24px in all, the height the rows and tiles that hold a split were sized for. */}
      <div className="flex flex-col gap-px">
        <ShareBar
          share={passed / total}
          color="var(--color-pass)"
          isPlain={isPlain}
        />
        <ShareBar
          share={undecided / total}
          color="var(--color-undecided)"
          isPlain={isPlain}
        />
        <ShareBar
          share={failed / total}
          color="var(--color-fail)"
          isPlain={isPlain}
        />
      </div>
      {/* After the bars, whose tracks are opaque and would hide it. */}
      {range && (
        <span
          className="absolute inset-y-0 bg-text/15"
          style={{
            left: `${range.low * 100}%`,
            right: `${(1 - range.high) * 100}%`,
          }}
        />
      )}
    </div>
  )
}

/** A ref to put on an element, and whether it is in or near the viewport. */
function useIsOnScreen(isWatching: boolean) {
  const [element, setElement] = useState<HTMLElement | null>(null)
  const [isOnScreen, setIsOnScreen] = useState(false)
  useEffect(() => {
    if (!element || !isWatching) return
    const observer = new IntersectionObserver(
      ([entry]) => setIsOnScreen(entry.isIntersecting),
      // A few rows ahead, so a bar is drawn before a scroll reaches it.
      { rootMargin: "200px 0px" }
    )
    observer.observe(element)
    return () => observer.disconnect()
  }, [element, isWatching])
  return [setElement, isOnScreen] as const
}
