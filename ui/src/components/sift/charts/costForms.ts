import type { TrialListItem } from "@/lib/api"
import { averageCost } from "@/lib/data/cost"
import { suitePassRate } from "@/lib/data/passRate"

/** The ways to draw pass rate with cost. `text` is the switch's choice, `label` its full name. */
export const COST_FORMS = [
  { id: "scatter", text: "scatter", label: "pass rate against cost" },
  { id: "pass-cost", text: "per pass", label: "cost of a pass" },
  { id: "bars", text: "bars", label: "rate and cost" },
] as const

export type CostForm = (typeof COST_FORMS)[number]["id"]

type Rated = { config: string; rate: number }
export type Priced = Rated & { cost: number }

const byName = (a: { config: string }, b: { config: string }) =>
  a.config.localeCompare(b.config)

const byRate = (a: Rated, b: Rated) => b.rate - a.rate || byName(a, b)

/**
 * The configs apart by what is known of them. A cost is dollars per trial over the trials that
 * recorded one.
 */
function sortedOut(
  trials: readonly TrialListItem[],
  configs: readonly string[]
) {
  const priced: Priced[] = []
  const unpriced: Rated[] = []
  const ungraded: string[] = []
  for (const config of configs) {
    const own = trials.filter((trial) => trial.config_slug === config)
    const rate = suitePassRate(own)
    const cost = averageCost(own)
    if (rate === null) ungraded.push(config)
    else if (cost === null) unpriced.push({ config, rate })
    else priced.push({ config, rate, cost })
  }
  return {
    priced,
    unpriced: unpriced.sort(byRate),
    ungraded: ungraded.sort(),
  }
}

/** The columns the rows of either form can be put in order by. */
export type CostSortKey = "config" | "rate" | "cost"
export type CostSort = {
  key: CostSortKey
  direction: "ascending" | "descending"
}

/** Where a column starts when it is picked: names from A, the best rate and the lowest cost first. */
export const FIRST_DIRECTION: Record<CostSortKey, CostSort["direction"]> = {
  config: "ascending",
  rate: "descending",
  cost: "ascending",
}

/** The order each form opens in. */
export const OPENING_SORT = {
  "pass-cost": { key: "cost", direction: "ascending" },
  bars: { key: "rate", direction: "descending" },
} as const satisfies Record<string, CostSort>

/** Rows with the same value stay in the order of their names, in either direction. */
function inOrder<Row extends Rated>(
  rows: Row[],
  { key, direction }: CostSort,
  costOf: (row: Row) => number
): Row[] {
  const sign = direction === "ascending" ? 1 : -1
  const valueOf = (row: Row) => (key === "rate" ? row.rate : costOf(row))
  return rows.sort((a, b) =>
    key === "config"
      ? sign * byName(a, b)
      : sign * (valueOf(a) - valueOf(b)) || byName(a, b)
  )
}

/**
 * What one pass costs: the average cost of a trial over the pass rate. A config that passed
 * nothing has no such figure and is apart.
 */
export function costOfPass(
  trials: readonly TrialListItem[],
  configs: readonly string[],
  sort: CostSort = OPENING_SORT["pass-cost"]
) {
  const { priced, unpriced, ungraded } = sortedOut(trials, configs)
  const rows = priced
    .filter(({ rate }) => rate > 0)
    .map((entry) => ({ ...entry, perPass: entry.cost / entry.rate }))
  return {
    rows: inOrder(rows, sort, ({ perPass }) => perPass),
    noPass: priced.filter(({ rate }) => rate === 0).sort(byName),
    unpriced,
    ungraded,
  }
}

/** Pass rate and cost side by side. */
export function rateAndCost(
  trials: readonly TrialListItem[],
  configs: readonly string[],
  sort: CostSort = OPENING_SORT.bars
) {
  const { priced, unpriced, ungraded } = sortedOut(trials, configs)
  return { rows: inOrder(priced, sort, ({ cost }) => cost), unpriced, ungraded }
}
