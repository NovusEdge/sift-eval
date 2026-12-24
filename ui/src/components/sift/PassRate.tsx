import { formatPercent } from "./format"

/** A pass rate in a table cell; its title says how many graded trials it covers. */
export function PassRate({
  rate,
  gradedTrials,
}: {
  /** Null when nothing was graded. */
  rate: number | null
  gradedTrials: number
}) {
  if (rate === null) return <span title="no graded trials">?</span>
  const trials = gradedTrials === 1 ? "trial" : "trials"
  return (
    <span title={`over ${gradedTrials} graded ${trials}`}>
      {formatPercent(rate)}
    </span>
  )
}
