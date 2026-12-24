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

/**
 * What one pass costs: the average cost of a trial over the pass rate, the cheapest first.
 * A config that passed nothing has no such figure and is apart.
 */
export function costOfPass(
  trials: readonly TrialListItem[],
  configs: readonly string[]
) {
  const { priced, unpriced, ungraded } = sortedOut(trials, configs)
  return {
    rows: priced
      .filter(({ rate }) => rate > 0)
      .map((entry) => ({ ...entry, perPass: entry.cost / entry.rate }))
      .sort((a, b) => a.perPass - b.perPass || byName(a, b)),
    noPass: priced.filter(({ rate }) => rate === 0).sort(byName),
    unpriced,
    ungraded,
  }
}

/** Pass rate and cost side by side, the highest pass rate first. */
export function rateAndCost(
  trials: readonly TrialListItem[],
  configs: readonly string[]
) {
  const { priced, unpriced, ungraded } = sortedOut(trials, configs)
  return { rows: priced.sort(byRate), unpriced, ungraded }
}
