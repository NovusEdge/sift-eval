import { formatCost } from "@/lib/data/cost"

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

export const AVERAGE_COST: Measure = {
  name: "average cost",
  format: formatCost,
}
