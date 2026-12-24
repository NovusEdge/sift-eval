import { describe, expect, it } from "vitest"

import type { TrialListItem } from "../../lib/api"
import { fixtureSummary, fixtureTrials } from "../../lib/fixtures"
import { testTrial } from "../../lib/data/testTrial"
import { figuresByConfig, seriesStyles } from "./figures"

const THRESHOLD = 0.05
const NOTHING_SHAKY = { stale_trials: [], uncertain_trials: [] }

const DAYS: Record<string, string> = {
  b1: "2026-12-01T00:00:00Z",
  b2: "2026-12-02T00:00:00Z",
  b3: "2026-12-03T00:00:00Z",
}

/** Four trials of one task in a batch, the first `passes` of them passing. */
function batchOf(batchId: string | null, passes: number): TrialListItem[] {
  return [0, 1, 2, 3].map((i) =>
    testTrial({
      batch_id: batchId,
      started_at: DAYS[batchId ?? "b3"],
      verdict: i < passes ? "pass" : "fail",
    })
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

  it("compares the newest tracked batch with the one before it", () => {
    const trials = [
      ...batchOf("b1", 1),
      ...batchOf("b2", 3),
      ...batchOf(null, 4),
    ]
    const [figures] = figuresByConfig(trials, trials, NOTHING_SHAKY, THRESHOLD)
    expect(figures.passRate?.rate).toBeCloseTo(8 / 12)
    expect(figures.change).toMatchObject({
      rate: 0.75,
      previousRate: 0.25,
      batch: { id: "b2" },
      previous: { id: "b1" },
      isWholeFigure: false,
    })
  })

  it("finds the previous batch when a filter hides it", () => {
    const shown = batchOf("b2", 3)
    const baseline = [...batchOf("b1", 1), ...shown, ...batchOf("b3", 0)]
    const [figures] = figuresByConfig(shown, baseline, NOTHING_SHAKY, THRESHOLD)
    expect(figures.change).toMatchObject({
      previousRate: 0.25,
      isWholeFigure: true,
    })
  })

  it("puts the warning on the change when shaky trials could reverse it", () => {
    const latest = batchOf("b2", 3)
    const trials = [...batchOf("b1", 2), ...latest]
    const summary = { ...NOTHING_SHAKY, stale_trials: latest.slice(0, 2) }
    const [figures] = figuresByConfig(trials, trials, summary, THRESHOLD)
    expect(figures.warning).toEqual({
      about: "change",
      reasons: [{ reason: "stale", count: 2 }],
      shakyTrials: 2,
    })
  })

  it("keeps the warning on the rate when the change holds either way", () => {
    const earlier = batchOf("b1", 1)
    const trials = [...earlier, ...batchOf("b2", 3)]
    const summary = { ...NOTHING_SHAKY, stale_trials: earlier.slice(0, 1) }
    const [figures] = figuresByConfig(trials, trials, summary, THRESHOLD)
    expect(figures.warning?.about).toBe("rate")
  })
})

describe("seriesStyles", () => {
  it("gives the accent to the config with the highest pass rate only", () => {
    const styles = seriesStyles([
      testTrial({ config_slug: "a", verdict: "fail" }),
      testTrial({ config_slug: "b", verdict: "pass" }),
      testTrial({ config_slug: "c", verdict: "pass" }),
    ])
    expect(styles.map(({ config, color }) => [config, color])).toEqual([
      ["a", "silver"],
      ["b", "accent"],
      ["c", "grey"],
    ])
  })
})
