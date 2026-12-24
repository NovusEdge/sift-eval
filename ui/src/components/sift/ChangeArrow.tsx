import { cn } from "@/lib/utils"

import { changeInPoints } from "./changeInPoints"
import { formatPercent } from "./format"

/** Points of change between two pass rates. Draws nothing without a previous rate. */
export function ChangeArrow({
  rate,
  previousRate,
}: {
  rate: number
  previousRate: number | null
}) {
  if (previousRate === null) return null
  const points = changeInPoints(rate, previousRate)
  const isNeutral = points === 0
  const isUp = points > 0
  const size = Math.abs(points)
  const from = `from ${formatPercent(previousRate)}`
  const label = isNeutral
    ? `no change ${from}`
    : `${isUp ? "up" : "down"} ${size} ${size === 1 ? "point" : "points"} ${from}`
  return (
    <span
      role="img"
      title={label}
      aria-label={label}
      className={cn(
        "font-mono text-base whitespace-nowrap",
        isNeutral ? "text-muted" : isUp ? "text-pass" : "text-fail"
      )}
    >
      {isNeutral ? "=" : `${isUp ? "▲" : "▼"} ${size}`}
    </span>
  )
}
