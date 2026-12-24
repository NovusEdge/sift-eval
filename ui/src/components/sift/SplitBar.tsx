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
  isPlain,
}: {
  passed: number
  undecided: number
  failed: number
  /** The pass rates shaky trials could lead to, as shares; drawn as a faint band. */
  range?: { low: number; high: number }
  /** For a row of a list that can run to hundreds; see `ShareBar`. */
  isPlain?: boolean
}) {
  const counts = `${passed} passed, ${undecided} undecided, ${failed} failed`
  const low = range && formatPercent(range.low)
  const high = range && formatPercent(range.high)
  const label =
    low === high
      ? counts
      : `${counts}. The pass rate could be ${low} to ${high}`
  const total = passed + undecided + failed || 1
  return (
    <div role="img" title={label} aria-label={label} className="relative py-1">
      <div className="flex flex-col gap-0.5">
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
