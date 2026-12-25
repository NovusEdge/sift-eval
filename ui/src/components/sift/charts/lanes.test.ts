import { describe, expect, it } from "vitest"

import { testTrial } from "@/lib/data/testTrial"
import type { SeriesPoint } from "@/lib/data/series"

import { laneChange, lanesOf, lanesThatFit } from "./lanes"
import { averageCostIn, PASS_RATE } from "./measure"
import type { ChartSeries } from "./PassRateLine"

const series: ChartSeries[] = ["low", "ungraded", "high"].map((config) => ({
  config,
  color: "silver",
}))

const point = (
  batchId: string,
  values: Record<string, number>,
  graded = 4
): SeriesPoint => ({
  batchId,
  startedAt: "2026-12-01T10:00:00Z",
  configs: Object.fromEntries(
    Object.entries(values).map(([config, rate]) => [
      config,
      { rate, trials: graded },
    ])
  ),
})

const ran = (config_slug: string, batch_id: string, task: string) =>
  testTrial({ config_slug, batch_id, task })

describe("lanesOf", () => {
  it("puts the highest latest value first and a config without one last", () => {
    const points = [
      point("1", { low: 0.9, high: 0.1 }),
      point("2", { high: 1 }),
    ]
    const lanes = lanesOf(points, series, [], PASS_RATE)
    expect(lanes.map(({ config }) => config)).toEqual([
      "high",
      "low",
      "ungraded",
    ])
  })

  it("warns about a change between batches that ran different tasks", () => {
    const trials = [ran("low", "1", "a"), ran("low", "2", "b")]
    const points = [point("1", { low: 1 }), point("2", { low: 0.5 })]
    const [lane] = lanesOf(points, series, trials, PASS_RATE)
    expect(lane.warnings).toHaveLength(1)
    expect(lane.warnings[0].reason).toContain("other task")
  })

  it("compares a config with its own batch before, past batches it sat out", () => {
    const trials = [
      ran("low", "1", "a"),
      ran("high", "2", "b"),
      ran("low", "3", "a"),
    ]
    const points = [
      point("1", { low: 0.5 }),
      point("2", { high: 1 }),
      point("3", { low: 0.75 }),
    ]
    const low = lanesOf(points, series, trials, PASS_RATE).find(
      ({ config }) => config === "low"
    )!
    expect(low.warnings).toEqual([])
    expect(laneChange(low, PASS_RATE)).toBe("+25")
  })

  it("warns where a rate on either side rests on too few graded trials", () => {
    const points = [point("1", { low: 1 }, 2), point("2", { low: 1 })]
    const [lane] = lanesOf(points, series, [], PASS_RATE)
    expect(lane.warnings).toEqual([{ reason: "few-trials", count: 2 }])
    const [cost] = lanesOf(points, series, [], averageCostIn(dollars))
    expect(cost.warnings).toEqual([])
  })
})

const dollars = { symbol: "$", rate: 1 }

describe("laneChange", () => {
  const changeOf = (values: number[], measure = PASS_RATE) => {
    const points = values.map((value, i) => point(String(i), { low: value }))
    const low = lanesOf(points, series, [], measure).find(
      ({ config }) => config === "low"
    )!
    return laneChange(low, measure)
  }

  it("is the difference of the two printed percentages", () => {
    expect(changeOf([1 / 3, 2 / 3])).toBe("+34")
  })

  it("is in the measure's own format when it is not a share", () => {
    expect(changeOf([0.5, 0.25], averageCostIn(dollars))).toMatch(/^-\$0\.25/)
  })

  it("is null after one batch", () => {
    expect(changeOf([1])).toBeNull()
  })
})

describe("lanesThatFit", () => {
  const sizes = { laneHeight: 40, moreHeight: 20 }

  it("shows every lane where they all fit, with no line for the rest", () => {
    expect(lanesThatFit(120, 3, sizes)).toBe(3)
  })

  it("leaves room for the line that counts the rest", () => {
    // Three lanes would fit the box, but not with the line under them.
    expect(lanesThatFit(130, 8, sizes)).toBe(2)
  })

  it("shows one lane in a box too low for any", () => {
    expect(lanesThatFit(10, 8, sizes)).toBe(1)
  })
})
