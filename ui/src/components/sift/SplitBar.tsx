import { formatPercent } from "./format"

/** Trials by outcome, always in the order passed, undecided, failed. */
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
  const label = range
    ? `${counts}. The pass rate could be ${formatPercent(range.low)} to ${formatPercent(range.high)}`
    : counts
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
        {failed > 0 && <span className="bg-fail" style={{ flex: failed }} />}
        {passed + undecided + failed === 0 && (
          <span className="flex-1 bg-line" />
        )}
      </div>
    </div>
  )
}
