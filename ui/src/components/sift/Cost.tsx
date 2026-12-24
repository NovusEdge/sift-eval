import { type Currency, formatCost } from "@/lib/data/cost"

const MEANING = "average cost of one trial"

export function Cost({
  usd,
  symbol,
  rate,
}: Currency & {
  /** Null when no trial recorded a cost. */
  usd: number | null
}) {
  return (
    <span
      title={usd === null ? `${MEANING}: not recorded` : MEANING}
      className="font-mono text-sm text-muted"
    >
      <span className="sr-only">{MEANING}: </span>
      {usd === null ? (
        <>
          <span aria-hidden>?</span>
          <span className="sr-only">not recorded</span>
        </>
      ) : (
        formatCost(usd, { symbol, rate })
      )}
    </span>
  )
}
