import { useEffect, useState } from "react"

import { cn } from "@/lib/utils"

import { formatPercent } from "./format"
import { ShareBar } from "./ShareBar"

const OUTCOMES = [
  { outcome: "passed", color: "var(--color-pass)" },
  { outcome: "undecided", color: "var(--color-undecided)" },
  { outcome: "failed", color: "var(--color-fail)" },
] as const

/**
 * Trials by outcome, one bar each, always in the order passed, undecided, failed. Each is
 * that outcome's share of the three together.
 */
export function SplitBar({
  passed,
  undecided,
  failed,
  range,
  isLabelled = false,
  isInLongList = false,
}: {
  passed: number
  undecided: number
  failed: number
  /** The pass rates shaky trials could lead to, as shares; drawn as a faint band. */
  range?: { low: number; high: number }
  /** Names each bar at its left. */
  isLabelled?: boolean
  /**
   * Draws the bars' canvases only while the split is on screen, and plain boxes otherwise:
   * 200 rows of canvases took two seconds to appear.
   */
  isInLongList?: boolean
}) {
  const [watch, isOnScreen] = useIsOnScreen(isInLongList)
  const isPlain = isInLongList && !isOnScreen
  const counts = { passed, undecided, failed }
  const inWords = `${passed} passed, ${undecided} undecided, ${failed} failed`
  const low = range && formatPercent(range.low)
  const high = range && formatPercent(range.high)
  const label =
    low === high
      ? inWords
      : `${inWords}. The pass rate could be ${low} to ${high}`
  const total = passed + undecided + failed
  // The passed bar ends at the pass rate, so the range lies along it.
  const band = range && (
    <span
      className="absolute -inset-y-0.5 bg-text/15"
      style={{
        left: `${range.low * 100}%`,
        right: `${(1 - range.high) * 100}%`,
      }}
    />
  )
  return (
    <div
      ref={watch}
      role="img"
      title={label}
      aria-label={label}
      className={cn(
        "grid items-center gap-y-0.5 py-px",
        isLabelled && "grid-cols-[auto_1fr] gap-x-2"
      )}
    >
      {OUTCOMES.map(({ outcome, color }) => (
        <div
          key={outcome}
          data-block={
            outcome === "undecided" && undecided === 0
              ? "split.undecided-zero"
              : undefined
          }
          // The hover text of one bar; the split's own says all three.
          title={
            outcome === "passed" && low !== high
              ? `${passed} / ${total} passed. The pass rate could be ${low} to ${high}`
              : `${counts[outcome]} / ${total} ${outcome}`
          }
          className="contents font-mono text-xs leading-3"
        >
          {isLabelled && <span className="text-muted">{outcome}</span>}
          <div className="relative">
            <ShareBar
              share={total ? counts[outcome] / total : 0}
              color={color}
              size="md"
              isPlain={isPlain}
            />
            {/* After the bar, whose track is opaque and would hide it. */}
            {outcome === "passed" && band}
          </div>
        </div>
      ))}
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
