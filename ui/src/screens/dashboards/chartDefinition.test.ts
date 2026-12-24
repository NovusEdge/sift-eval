import { describe, expect, it } from "vitest"

import {
  type ChartType,
  type Grouping,
  type MeasureId,
  unavailableReason,
  withFittingType,
  withType,
} from "./chartDefinition"

type Choice = [measure: MeasureId, grouping: Grouping]

const offeredAndRefused: [ChartType, Choice, Choice][] = [
  ["line", ["pass-rate", "batch"], ["pass-rate", "task"]],
  ["bar", ["trials", "check"], ["pass-rate", "check"]],
  ["range", ["pass-rate", "task"], ["trials", "task"]],
  ["scatter", ["failures", "check"], ["pass-rate", "check"]],
  ["strip", ["average-cost", "batch"], ["trials", "batch"]],
  ["split", ["trials", "task"], ["pass-rate", "task"]],
  ["grid", ["trials", "task"], ["trials", "check"]],
  ["radar", ["pass-rate", "task"], ["pass-rate", "batch"]],
]

describe("unavailableReason", () => {
  it.each(offeredAndRefused)(
    "offers %s only where the data can fill it",
    (type, offered, refused) => {
      const reason = ([measure, grouping]: Choice) =>
        unavailableReason(withType({ type: "bar", measure, grouping }, type))
      expect(reason(offered)).toBeNull()
      expect(reason(refused)).not.toBeNull()
    }
  )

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
