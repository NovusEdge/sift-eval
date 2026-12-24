import { describe, expect, it } from "vitest"

import { testTrial } from "@/lib/data/testTrial"

import { type ConfigRow, rankConfigRows, type Sort } from "./configRows"

function row(
  config: string,
  {
    rate = null,
    cost = null,
    trials = 1,
  }: { rate?: number | null; cost?: number | null; trials?: number } = {}
): ConfigRow {
  return {
    figures: {
      config,
      averageCostUsd: cost,
      passRate: rate === null ? null : { rate, low: rate, high: rate },
      passed: 0,
      undecided: 0,
      failed: 0,
      errored: 0,
      ungraded: 0,
      warning: null,
      lastBatch: null,
    },
    trials: Array.from({ length: trials }, () => testTrial()),
    consistency: undefined,
  }
}

const names = (rows: ConfigRow[]) => rows.map(({ figures }) => figures.config)

describe("rankConfigRows", () => {
  it("breaks a tie by trials and then by name", () => {
    const sort: Sort = { key: "passRate", direction: "descending" }
    const { rated } = rankConfigRows(
      [
        row("b", { rate: 1, trials: 2 }),
        row("low", { rate: 0.5, trials: 9 }),
        row("c", { rate: 1, trials: 5 }),
        row("a", { rate: 1, trials: 2 }),
      ],
      sort
    )

    expect(names(rated)).toEqual(["c", "a", "b", "low"])
  })

  it("keeps a missing value last in both directions", () => {
    const rows = [
      row("free", { rate: 1 }),
      row("dear", { rate: 1, cost: 2 }),
      row("cheap", { rate: 1, cost: 1 }),
    ]

    const up = rankConfigRows(rows, { key: "cost", direction: "ascending" })
    const down = rankConfigRows(rows, { key: "cost", direction: "descending" })

    expect(names(up.rated)).toEqual(["cheap", "dear", "free"])
    expect(names(down.rated)).toEqual(["dear", "cheap", "free"])
  })

  it("keeps configs without a pass rate apart, in the sort's order", () => {
    const { rated, unrated } = rankConfigRows(
      [
        row("never-ran", { trials: 9 }),
        row("graded", { rate: 0, trials: 1 }),
        row("broke", { trials: 2 }),
      ],
      { key: "trials", direction: "ascending" }
    )

    expect(names(rated)).toEqual(["graded"])
    expect(names(unrated)).toEqual(["broke", "never-ran"])
  })
})
