import { describe, expect, it } from "vitest"

import type { TrialListItem, TrialVerdict } from "../../lib/api"
import { testTrial } from "../../lib/data/testTrial"
import { fixtureSummary, fixtureTrials } from "../../lib/fixtures"
import {
  costDots,
  figuresByConfig,
  lastBatchSentence,
  seriesStyles,
} from "./figures"

const THRESHOLD = 0.05
const NOTHING_SHAKY = { stale_trials: [], uncertain_trials: [] }

const DAYS: Record<string, string> = {
  b1: "2026-12-01T00:00:00Z",
  b2: "2026-12-02T00:00:00Z",
  b3: "2026-12-03T00:00:00Z",
}

function trialsWith(
  verdicts: TrialVerdict[],
  fields: Partial<TrialListItem> = {}
): TrialListItem[] {
  return verdicts.map((verdict) => testTrial({ ...fields, verdict }))
}

/** Four trials of one task in a batch, the first `passes` of them passing. */
function batchOf(batchId: string | null, passes: number): TrialListItem[] {
  return trialsWith(
    [0, 1, 2, 3].map((i) => (i < passes ? "pass" : "fail")),
    { batch_id: batchId, started_at: DAYS[batchId ?? "b3"] }
  )
}

describe("figuresByConfig", () => {
  it("accounts for every fixture trial", () => {
    const trials = fixtureTrials()
    const all = figuresByConfig(trials, trials, fixtureSummary(), THRESHOLD)
    const total = (count: "passed" | "failed" | "undecided") =>
      all.reduce((sum, figures) => sum + figures[count], 0)
    expect(all.map(({ config }) => config)).toEqual([
      "careful",
      "default",
      "fast",
    ])
    expect([total("passed"), total("failed"), total("undecided")]).toEqual([
      74, 35, 11,
    ])
  })

  it("compares the last tracked batch with the one before it", () => {
    const trials = [
      ...batchOf("b1", 1),
      ...batchOf("b2", 3),
      ...batchOf(null, 4),
    ]
    const [figures] = figuresByConfig(trials, trials, NOTHING_SHAKY, THRESHOLD)
    expect(figures.passRate?.rate).toBeCloseTo(8 / 12)
    expect(figures.lastBatch).toMatchObject({
      rate: 0.75,
      previousRate: 0.25,
      batch: { id: "b2" },
      previous: { id: "b1" },
      rateWarning: null,
      changeWarning: null,
    })
  })

  it("passes over a newer batch that holds only errors", () => {
    const errored = trialsWith(["error", "error"], {
      batch_id: "b3",
      started_at: DAYS.b3,
    })
    const trials = [...batchOf("b1", 1), ...batchOf("b2", 3), ...errored]
    const [figures] = figuresByConfig(trials, trials, NOTHING_SHAKY, THRESHOLD)
    expect(figures.lastBatch?.batch.id).toBe("b2")
  })

  it("counts the grading errors apart from trials that have no grade", () => {
    const trials = trialsWith(["pass", "error", "error", "ungraded"])
    const [figures] = figuresByConfig(trials, trials, NOTHING_SHAKY, THRESHOLD)
    expect(figures).toMatchObject({ errored: 2, ungraded: 1 })
  })

  it("finds the previous batch when a filter hides it", () => {
    const shown = batchOf("b2", 3)
    const baseline = [...batchOf("b1", 1), ...shown, ...batchOf("b3", 0)]
    const [figures] = figuresByConfig(shown, baseline, NOTHING_SHAKY, THRESHOLD)
    expect(figures.lastBatch?.previousRate).toBe(0.25)
  })

  it("gives a running batch no change, and takes none from it", () => {
    const trials = [...batchOf("b1", 1), ...batchOf("b2", 3)]
    const running = new Set(["b2"])
    const of = (shown: TrialListItem[]) =>
      figuresByConfig(shown, trials, NOTHING_SHAKY, THRESHOLD, running)[0]
    expect(of(trials)).toMatchObject({ lastBatch: null, isOnlyRunning: false })
    expect(of(trials.slice(4))).toMatchObject({
      lastBatch: null,
      isOnlyRunning: true,
    })
  })

  it("marks the rate and the change each over its own trials", () => {
    const earlier = batchOf("b1", 2)
    const latest = batchOf("b2", 3)
    const trials = [...earlier, ...latest]
    const summary = {
      ...NOTHING_SHAKY,
      stale_trials: [earlier[0], latest[0], latest[1]],
    }
    const [figures] = figuresByConfig(trials, trials, summary, THRESHOLD)
    expect(figures.warning).toEqual({
      reasons: [{ reason: "stale", count: 3 }],
      shakyTrials: 3,
    })
    expect(figures.lastBatch).toMatchObject({
      rateWarning: null,
      changeWarning: {
        reasons: [{ reason: "stale", count: 2 }],
        shakyTrials: 2,
      },
    })
  })

  it("marks the last batch's rate when it could move but the change holds", () => {
    const latest = batchOf("b2", 3)
    const trials = [...batchOf("b1", 1), ...latest]
    const summary = { ...NOTHING_SHAKY, stale_trials: [latest[0]] }
    const [figures] = figuresByConfig(trials, trials, summary, THRESHOLD)
    expect(figures.lastBatch).toMatchObject({
      rateWarning: {
        reasons: [{ reason: "stale", count: 1 }],
        shakyTrials: 1,
      },
      changeWarning: null,
    })
  })

  it("marks only the overall rate when no shaky trial is in the last batch", () => {
    const earlier = batchOf("b1", 1)
    const trials = [...earlier, ...batchOf("b2", 3)]
    const summary = { ...NOTHING_SHAKY, stale_trials: [earlier[0]] }
    const [figures] = figuresByConfig(trials, trials, summary, THRESHOLD)
    expect(figures.warning).not.toBeNull()
    expect(figures.lastBatch).toMatchObject({
      rateWarning: null,
      changeWarning: null,
    })
  })

  it("marks a change from a previous batch with too few graded trials", () => {
    const trials = [...batchOf("b1", 0).slice(0, 1), ...batchOf("b2", 3)]
    const [figures] = figuresByConfig(trials, trials, NOTHING_SHAKY, THRESHOLD)
    expect(figures.lastBatch?.rateWarning).toBeNull()
    expect(figures.lastBatch?.changeWarning?.reasons).toEqual([
      { reason: "graded in the batch before, too few to rely on", count: 1 },
    ])
  })
})

describe("seriesStyles", () => {
  const good = trialsWith(["pass", "pass", "pass", "fail"], {
    config_slug: "good",
  })
  const lucky = trialsWith(["pass"], { config_slug: "lucky" })
  const poor = trialsWith(["fail", "fail", "fail"], { config_slug: "poor" })

  const colors = (trials: TrialListItem[], shown: string[]) =>
    seriesStyles(trials, new Set(shown)).map(({ config, color }) => [
      config,
      color,
    ])

  it("puts the best config with enough trials first, then ranks by pass rate", () => {
    expect(
      colors([...good, ...lucky, ...poor], ["good", "lucky", "poor"])
    ).toEqual([
      ["good", "accent"],
      ["lucky", expect.any(String)],
      ["poor", expect.any(String)],
    ])
  })

  it("ranks configs with the same pass rate by trial count, then by name", () => {
    const tied = [
      ...trialsWith(["fail"], { config_slug: "zed" }),
      ...trialsWith(["fail"], { config_slug: "abe" }),
      ...trialsWith(["fail", "fail"], { config_slug: "more" }),
    ]
    expect(colors([...good, ...tied], ["good", "zed", "abe", "more"])).toEqual([
      ["good", "accent"],
      ["more", expect.any(String)],
      ["abe", expect.any(String)],
      ["zed", expect.any(String)],
    ])
  })

  it("leads with the best of all when none has enough trials", () => {
    expect(colors([...good.slice(3), ...lucky], ["good", "lucky"])).toEqual([
      ["lucky", "accent"],
      ["good", expect.any(String)],
    ])
  })

  it("gives the accent to the best shown config when a filter hides the lead", () => {
    const trials = [...good, ...lucky, ...poor]
    // By pass rate over every trial, `poor` ranks below `lucky`; only `poor` has enough
    // trials to lead, so it takes the accent. Both keep the shape of their rank, and `lucky`
    // the colour.
    expect(seriesStyles(trials, new Set(["lucky", "poor"]))).toMatchObject([
      { config: "poor", color: "accent", shape: "triangle" },
      { config: "lucky", color: "pink", shape: "square" },
    ])
  })
})

describe("lastBatchSentence", () => {
  it.each([
    [1, 1, "100%, the same as the batch before"],
    [0.38, 0.51, "38%, down 13 from 51%"],
    [0.38, 0.29, "38%, up 9 from 29%"],
    [1, null, "First graded batch: 100%"],
  ])("says %s after %s", (rate, previousRate, sentence) => {
    expect(lastBatchSentence(rate, previousRate)).toBe(sentence)
  })
})

describe("costDots", () => {
  it("draws no dot for a config without a cost or without a rate", () => {
    const trials = [
      testTrial({ config_slug: "both", cost_usd: 0.2 }),
      testTrial({ config_slug: "no-cost", cost_usd: null }),
      testTrial({ config_slug: "no-rate", verdict: "error" }),
    ]
    const shown = new Set(["both", "no-cost", "no-rate"])
    const series = seriesStyles(trials, shown)
    const dots = costDots(trials, series, NOTHING_SHAKY, THRESHOLD)
    expect(dots).toMatchObject([{ config: "both", x: 0.2, y: 1, trials: 1 }])
  })

  it("warns about the configs whose tile warns, at the same threshold", () => {
    const undecided = testTrial({
      config_slug: "undecided",
      verdict: "uncertain",
      cost_usd: 1,
    })
    const passes = (config_slug: string, count: number) =>
      trialsWith(Array(count).fill("pass"), { config_slug, cost_usd: 1 })
    const trials = [
      ...passes("few", 1),
      ...passes("solid", 4),
      ...passes("undecided", 3),
      undecided,
    ]
    const summary = { stale_trials: [], uncertain_trials: [undecided] }
    const series = seriesStyles(trials, new Set(["few", "solid", "undecided"]))
    const warned = (threshold: number) => {
      const dots = costDots(trials, series, summary, threshold)
      const tiles = figuresByConfig(trials, trials, summary, threshold)
      // Dots are in rank order and tiles by name.
      expect(
        Object.fromEntries(dots.map((dot) => [dot.config, dot.warning]))
      ).toEqual(
        Object.fromEntries(tiles.map((tile) => [tile.config, tile.warning]))
      )
      return dots.filter(({ warning }) => warning).map(({ config }) => config)
    }
    expect(warned(0.05)).toEqual(["few", "undecided"])
    // One undecided trial out of four moves the rate by 25 points.
    expect(warned(0.3)).toEqual(["few"])
  })
})
