import { type Currency, formatCost } from "@/lib/data/cost"

import { formatPercent } from "../format"

/** What a chart's numbers are, and how to print one. */
export type Measure = {
  /** Lower case, as it reads inside a sentence: "pass rate". */
  name: string
  format: (value: number) => string
  /** A share from 0 to 1, which an axis then spans in full. */
  isShare?: boolean
}

export const PASS_RATE: Measure = {
  name: "pass rate",
  format: formatPercent,
  isShare: true,
}

/** Values stay in dollars; the currency only changes how they print. */
export const averageCostIn = (currency: Currency): Measure => ({
  name: "average cost",
  format: (usd) => formatCost(usd, currency),
})
