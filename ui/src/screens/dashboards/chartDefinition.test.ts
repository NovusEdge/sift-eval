import { describe, expect, it } from "vitest"

import {
  CHART_TYPES,
  GROUPINGS,
  MEASURES,
  unavailableReason,
  withFittingType,
  withType,
} from "./chartDefinition"

const NONE: string[] = []

/** The measures each type offers, for every trial grouping and then for check. */
const VALID = {
  line: { batch: [...MEASURES], otherTrialGroupings: NONE, check: NONE },
  bar: {
    batch: [...MEASURES],
    otherTrialGroupings: [...MEASURES],
    check: ["trials", "failures"],
  },
  range: {
    batch: ["pass-rate"],
    otherTrialGroupings: ["pass-rate"],
    check: NONE,
  },
  scatter: {
    batch: [...MEASURES],
    otherTrialGroupings: [...MEASURES],
    check: ["trials", "failures"],
  },
  strip: {
    batch: ["average-cost"],
    otherTrialGroupings: ["average-cost"],
    check: NONE,
  },
  split: { batch: ["trials"], otherTrialGroupings: ["trials"], check: NONE },
  grid: {
    batch: [...MEASURES],
    otherTrialGroupings: [...MEASURES],
    check: NONE,
  },
  radar: {
    batch: NONE,
    task: ["pass-rate"],
    otherTrialGroupings: NONE,
    check: NONE,
  },
}

describe("unavailableReason", () => {
  it.each(CHART_TYPES)("offers %s only where the data can fill it", (type) => {
    for (const grouping of GROUPINGS) {
      const offered = MEASURES.filter(
        (measure) =>
          !unavailableReason(withType({ type: "bar", measure, grouping }, type))
      )
      // A radar is the one type that takes a single trial grouping of those besides batch.
      const byName: Record<string, string[] | undefined> = VALID[type]
      const expected = byName[grouping] ?? VALID[type].otherTrialGroupings
      expect(offered, grouping).toEqual(expected)
    }
  })

  it("refuses the same measure or grouping twice", () => {
    const scatter = {
      type: "scatter",
      measure: "trials",
      grouping: "task",
      secondMeasure: "trials",
    } as const
    const grid = {
      type: "grid",
      measure: "trials",
      grouping: "task",
      secondGrouping: "task",
    } as const
    expect(unavailableReason(scatter)).not.toBeNull()
    expect(unavailableReason(grid)).not.toBeNull()
  })

  it("refuses a check as the second grouping, and a rate as its second measure", () => {
    expect(
      unavailableReason({
        type: "grid",
        measure: "failures",
        grouping: "task",
        secondGrouping: "check",
      })
    ).not.toBeNull()
    expect(
      unavailableReason({
        type: "scatter",
        measure: "failures",
        grouping: "check",
        secondMeasure: "pass-rate",
      })
    ).not.toBeNull()
  })
})

describe("withFittingType", () => {
  it("keeps the type and repairs a second measure that no longer fits", () => {
    expect(
      withFittingType({
        type: "scatter",
        measure: "average-cost",
        grouping: "config",
        secondMeasure: "average-cost",
      })
    ).toEqual({
      type: "scatter",
      measure: "average-cost",
      grouping: "config",
      secondMeasure: "pass-rate",
    })
  })

  it("falls back to a bar when the new grouping rules the type out", () => {
    expect(
      withFittingType({ type: "line", measure: "trials", grouping: "check" })
    ).toEqual({ type: "bar", measure: "trials", grouping: "check" })
  })
})
