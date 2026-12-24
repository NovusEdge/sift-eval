import { formatPercent } from "./format"

// A bar with one outcome has no neighbour to compare its colour with. Not the diagonal hatch
// of `ConsistencyBars`, which stands for tasks that fail only sometimes.
const DASHES =
  "bg-[repeating-linear-gradient(90deg,var(--color-fail)_0_5px,transparent_5px_7px)]"

/**
 * Trials by outcome, always in the order passed, undecided, failed: solid, outlined and
 * dashed.
 */
export function SplitBar({
  passed,
  undecided,
  failed,
  range,
}: {
  passed: number
  undecided: number
  failed: number
  /** The pass rates shaky trials could lead to, as shares; drawn as a faint band. */
  range?: { low: number; high: number }
}) {
  const counts = `${passed} passed, ${undecided} undecided, ${failed} failed`
  const low = range && formatPercent(range.low)
  const high = range && formatPercent(range.high)
  const label =
    low === high
      ? counts
      : `${counts}. The pass rate could be ${low} to ${high}`
  return (
    <div role="img" title={label} aria-label={label} className="relative py-1">
      {range && (
        <span
          className="absolute inset-y-0 bg-text/15"
          style={{
            left: `${range.low * 100}%`,
            right: `${(1 - range.high) * 100}%`,
          }}
        />
      )}
      <div className="relative flex h-1.5 gap-[3px]">
        {passed > 0 && <span className="bg-pass" style={{ flex: passed }} />}
        {undecided > 0 && (
          <span
            className="border-[1.5px] border-undecided"
            style={{ flex: undecided }}
          />
        )}
        {failed > 0 && <span className={DASHES} style={{ flex: failed }} />}
        {passed + undecided + failed === 0 && (
          <span className="flex-1 bg-line" />
        )}
      </div>
    </div>
  )
}
