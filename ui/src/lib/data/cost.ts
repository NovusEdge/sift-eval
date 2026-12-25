import type { TrialListItem } from "../api"

export type Currency = {
  symbol: string
  /** How many units of the currency one US dollar buys; sift records dollars. */
  rate: number
}

export const USD: Currency = { symbol: "$", rate: 1 }
// The European Central Bank's reference rate of 2026-12-24, 1 euro for 1.0695 dollars. It is
// only where the rate starts: Settings lets the person correct it.
export const EUR: Currency = { symbol: "€", rate: 0.935 }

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

export function formatCost(usd: number, { symbol, rate }: Currency): string {
  const amount = usd * rate
  if (amount > 0 && amount < 1) {
    const text = amount.toLocaleString("en-US", {
      minimumSignificantDigits: 2,
      maximumSignificantDigits: 2,
    })
    // An amount such as 0.995 rounds up to a whole unit, which has two decimals.
    if (text !== "1.0") return symbol + text
  }
  return (
    symbol +
    amount.toLocaleString("en-US", {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    })
  )
}
