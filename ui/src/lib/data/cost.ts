import type { TrialListItem } from "../api"

export type Currency = {
  symbol: string
  /** How many units of the currency one US dollar buys; sift records dollars. */
  rate: number
}

/** Dollars per trial over the trials that recorded a cost, or null when none did. */
export function averageCost(trials: readonly TrialListItem[]): number | null {
  const costs = trials.flatMap((trial) => trial.cost_usd ?? [])
  if (costs.length === 0) return null
  return costs.reduce((sum, cost) => sum + cost, 0) / costs.length
}

export function formatCost(usd: number, { symbol, rate }: Currency): string {
  const amount = usd * rate
  // Compared as rounded: 0.996 to two significant digits is "1.0", not "1.00".
  const isUnderOneUnit = amount > 0 && Number(amount.toPrecision(2)) < 1
  const digits: Intl.NumberFormatOptions = isUnderOneUnit
    ? { minimumSignificantDigits: 2, maximumSignificantDigits: 2 }
    : { minimumFractionDigits: 2, maximumFractionDigits: 2 }
  return symbol + amount.toLocaleString("en-US", digits)
}
