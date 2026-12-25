import type { TrialListItem } from "../api"

/** Dollars per trial over the trials that recorded a cost, or null when none did. */
export function averageCost(trials: readonly TrialListItem[]): number | null {
  const costs = trials.flatMap((trial) => trial.cost_usd ?? [])
  if (costs.length === 0) return null
  return costs.reduce((sum, cost) => sum + cost, 0) / costs.length
}

/** Dollars over the trials that recorded a cost, and how many did; null when none did. */
export function totalCost(
  trials: readonly TrialListItem[]
): { usd: number; recordedTrials: number } | null {
  const costs = trials.flatMap((trial) => trial.cost_usd ?? [])
  if (costs.length === 0) return null
  const usd = costs.reduce((sum, cost) => sum + cost, 0)
  return { usd, recordedTrials: costs.length }
}

export function formatCost(usd: number): string {
  if (usd > 0 && usd < 1) {
    const text = usd.toLocaleString("en-US", {
      minimumSignificantDigits: 2,
      maximumSignificantDigits: 2,
    })
    // An amount such as 0.995 rounds up to a whole dollar, which has two decimals.
    if (text !== "1.0") return "$" + text
  }
  return (
    "$" +
    usd.toLocaleString("en-US", {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    })
  )
}
