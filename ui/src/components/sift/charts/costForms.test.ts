import { describe, expect, it } from "vitest"

import type { TrialListItem } from "@/lib/api"
import { testTrial } from "@/lib/data/testTrial"

import { costOfPass, rateAndCost } from "./costForms"

const trial = (
  config_slug: string,
  verdict: TrialListItem["verdict"],
  cost_usd: number | null
) => testTrial({ config_slug, verdict, cost_usd })

const trials = [
  // 0.10 a trial, half passed: 0.20 a pass.
  trial("half", "pass", 0.1),
  trial("half", "fail", 0.1),
  trial("b-all", "pass", 0.05),
  trial("a-all", "pass", 0.05),
  trial("never", "fail", 0.01),
  trial("free", "pass", null),
  trial("broken", "error", 0.5),
]
const configs = ["half", "b-all", "a-all", "never", "free", "broken"]
const names = (rows: { config: string }[]) => rows.map(({ config }) => config)

describe("costOfPass", () => {
  it("divides cost by pass rate, cheapest first and ties by name", () => {
    const { rows } = costOfPass(trials, configs)
    expect(names(rows)).toEqual(["a-all", "b-all", "half"])
    expect(rows[2].perPass).toBeCloseTo(0.2)
  })

  it("keeps a config without a pass, a cost or a grade apart", () => {
    const { noPass, unpriced, ungraded } = costOfPass(trials, configs)
    expect(noPass).toEqual([{ config: "never", rate: 0, cost: 0.01 }])
    expect(unpriced).toEqual([{ config: "free", rate: 1 }])
    expect(ungraded).toEqual(["broken"])
  })
})

describe("rateAndCost", () => {
  it("puts the highest pass rate first, ties by name", () => {
    const { rows, unpriced } = rateAndCost(trials, configs)
    expect(names(rows)).toEqual(["a-all", "b-all", "half", "never"])
    expect(names(unpriced)).toEqual(["free"])
  })
})
