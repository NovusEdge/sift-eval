import { describe, expect, it } from "vitest"

import type { TrialListItem } from "../../lib/api"
import { testTrial } from "../../lib/data/testTrial"
import { fixtureSummary, fixtureTrials } from "../../lib/fixtures"
import { type ExperimentGroup, experimentGroups } from "./experimentGroups"

const THRESHOLD = 0.05
const NOTHING_SHAKY = { stale_trials: [], uncertain_trials: [] }

const DAYS: Record<string, string> = {
  b1: "2026-12-01T00:00:00Z",
  b2: "2026-12-02T00:00:00Z",
  b3: "2026-12-03T00:00:00Z",
}

/** Four trials of one task in a batch, the first `passes` of them passing. */
function batchOf(
  batchId: string | null,
  passes: number,
  fields: Partial<TrialListItem> = {}
): TrialListItem[] {
  return [0, 1, 2, 3].map((i) =>
    testTrial({
      batch_id: batchId,
      started_at: DAYS[batchId ?? "b3"],
      verdict: i < passes ? "pass" : "fail",
      ...fields,
    })
  )
}

const outline = (groups: ExperimentGroup[]) =>
  groups.map(({ name, batches }) => [name, batches.map(({ id }) => id)])

const rowOf = (groups: ExperimentGroup[], batchId: string) =>
  groups.flatMap(({ batches }) => batches).find(({ id }) => id === batchId)

describe("experimentGroups", () => {
  it("accounts for every fixture trial", () => {
    const trials = fixtureTrials()
    const groups = experimentGroups(trials, trials, fixtureSummary(), THRESHOLD)
    expect(
      groups.map(({ name, batches }) => [
        name,
        batches.map((batch) => [batch.trials, batch.previousRate !== null]),
      ])
    ).toEqual([
      [
        "prompt-v2",
        [
          [48, true],
          [48, true],
        ],
      ],
      ["untracked", [[24, false]]],
    ])
    const rows = groups.flatMap(({ batches }) => batches)
    const total = (count: "passed" | "failed" | "undecided") =>
      rows.reduce((sum, row) => sum + row[count], 0)
    expect([total("passed"), total("failed"), total("undecided")]).toEqual([
      74, 35, 11,
    ])
  })

  it("puts the newest first, and what is untracked last", () => {
    const trials = [
      ...batchOf(null, 4),
      ...batchOf("b3", 4),
      ...batchOf("b2", 4, { experiment: "newer" }),
      ...batchOf("b1", 4, { experiment: "older" }),
    ]
    const groups = experimentGroups(trials, trials, NOTHING_SHAKY, THRESHOLD)
    expect(outline(groups)).toEqual([
      ["newer", ["b2"]],
      ["older", ["b1"]],
      ["untracked", ["b3", "untracked"]],
    ])
  })

  it("compares each config with the last batch that ran it, in any experiment", () => {
    const latest = { experiment: "x" }
    const trials = [
      ...batchOf("b1", 0, { config_slug: "fast" }),
      ...batchOf("b2", 4),
      ...batchOf("b3", 3, latest),
      ...batchOf("b3", 3, { ...latest, config_slug: "fast" }),
    ]
    const groups = experimentGroups(trials, trials, NOTHING_SHAKY, THRESHOLD)
    expect(rowOf(groups, "b3")?.previousRate).toBe(0.5)
  })

  it("has no previous rate when one of its configs never ran before", () => {
    const trials = [
      ...batchOf("b1", 4),
      ...batchOf("b2", 4),
      ...batchOf("b2", 0, { config_slug: "new" }),
    ]
    const groups = experimentGroups(trials, trials, NOTHING_SHAKY, THRESHOLD)
    expect(rowOf(groups, "b2")?.previousRate).toBeNull()
  })

  it("finds the previous batch when a filter hides it", () => {
    const shown = batchOf("b2", 3)
    const evalTrials = [...batchOf("b1", 1), ...shown]
    const groups = experimentGroups(shown, evalTrials, NOTHING_SHAKY, THRESHOLD)
    expect(rowOf(groups, "b2")?.previousRate).toBe(0.25)
  })

  it("warns about the change when shaky trials could reverse it", () => {
    const latest = batchOf("b2", 3)
    const trials = [...batchOf("b1", 2), ...latest]
    const summary = { ...NOTHING_SHAKY, stale_trials: latest.slice(0, 2) }
    const groups = experimentGroups(trials, trials, summary, THRESHOLD)
    expect(rowOf(groups, "b2")).toMatchObject({
      rateWarning: null,
      changeWarning: { reasons: [{ reason: "stale", count: 2 }] },
    })
  })
})
