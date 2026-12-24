import { formatPercent } from "@/components/sift/format"

export function PassRate({
  rate,
  gradedTrials,
}: {
  /** Null when nothing was graded. */
  rate: number | null
  gradedTrials: number
}) {
  if (rate === null) return <span title="no graded trials">–</span>
  const trials = gradedTrials === 1 ? "trial" : "trials"
  return (
    <span title={`over ${gradedTrials} graded ${trials}`}>
      {formatPercent(rate)}
    </span>
  )
}
