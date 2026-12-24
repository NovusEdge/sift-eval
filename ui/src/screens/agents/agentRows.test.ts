import { describe, expect, it } from "vitest"

import type { TrialListItem } from "../../lib/api"
import { testTrial } from "../../lib/data/testTrial"
import { fixtureSummary, fixtureTrials } from "../../lib/fixtures"
import { agentRows } from "./agentRows"

const THRESHOLD = 0.05
const NOTHING_SHAKY = { configs: {}, stale_trials: [], uncertain_trials: [] }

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

describe("agentRows", () => {
  it("lists the fixture agents by config, the newest version first", () => {
    const trials = fixtureTrials()
    const rows = agentRows(trials, trials, fixtureSummary(), THRESHOLD)
    expect(
      rows.map(({ agent, lastBatch }) => [
        agent.configs.join(),
        agent.version,
        agent.trials,
        lastBatch !== null,
      ])
    ).toEqual([
      ["careful", "2.1.90", 32, true],
      ["careful", "2.1.84", 8, false],
      ["default", "2.1.90", 32, true],
      ["default", "2.1.84", 8, false],
      ["fast", "codex-cli 0.98.0", 40, true],
    ])
  })

  it("compares the agent's latest batch with its own previous one", () => {
    const trials = [
      ...batchOf("b1", 1),
      // Another agent of the same config ran in between.
      ...batchOf("b2", 4, { agent_id: "agent-2" }),
      ...batchOf("b3", 3),
      ...batchOf(null, 4),
    ]
    const rows = agentRows(trials, trials, NOTHING_SHAKY, THRESHOLD)
    const [first, second] = ["agent-1", "agent-2"].map((id) =>
      rows.find(({ agent }) => agent.agentId === id)
    )
    expect(first?.lastBatch).toMatchObject({ rate: 0.75, previousRate: 0.25 })
    expect(second?.lastBatch).toBeNull()
  })

  it("passes over a batch of errors to find the previous one", () => {
    const trials = [
      ...batchOf("b1", 1),
      ...batchOf("b2", 0, { verdict: "error" }),
      ...batchOf("b3", 3),
    ]
    const [row] = agentRows(trials, trials, NOTHING_SHAKY, THRESHOLD)
    expect(row.lastBatch).toMatchObject({ rate: 0.75, previousRate: 0.25 })
  })

  it("finds the previous batch when a filter hides it", () => {
    const shown = batchOf("b2", 3)
    const evalTrials = [...batchOf("b1", 1), ...shown, ...batchOf("b3", 0)]
    const [row] = agentRows(shown, evalTrials, NOTHING_SHAKY, THRESHOLD)
    expect(row.lastBatch).toMatchObject({ rate: 0.75, previousRate: 0.25 })
  })

  it("warns about the change when shaky trials could reverse it", () => {
    const latest = batchOf("b2", 3)
    const trials = [...batchOf("b1", 2), ...latest]
    const summary = { ...NOTHING_SHAKY, stale_trials: latest.slice(0, 2) }
    const [row] = agentRows(trials, trials, summary, THRESHOLD)
    expect(row.lastBatch).toMatchObject({
      rateWarning: null,
      changeWarning: { reasons: [{ reason: "stale", count: 2 }] },
    })
  })

  it("warns about the last batch's rate when a wide range leaves the change as it is", () => {
    const latest = batchOf("b2", 3)
    const trials = [...batchOf("b1", 1), ...latest]
    // One of the passing trials, so the rate is 0.5 to 0.75 against 0.25.
    const summary = { ...NOTHING_SHAKY, stale_trials: latest.slice(0, 1) }
    const [row] = agentRows(trials, trials, summary, THRESHOLD)
    expect(row.lastBatch).toMatchObject({
      rateWarning: { reasons: [{ reason: "stale", count: 1 }] },
      changeWarning: null,
    })
  })

  it("keeps shaky trials of an earlier batch out of the last batch's warnings", () => {
    const earlier = batchOf("b1", 1)
    const trials = [...earlier, ...batchOf("b2", 3)]
    const summary = { ...NOTHING_SHAKY, stale_trials: earlier.slice(0, 1) }
    const [row] = agentRows(trials, trials, summary, THRESHOLD)
    expect(row.rateWarning?.reasons).toEqual([{ reason: "stale", count: 1 }])
    expect(row.lastBatch).toMatchObject({
      rateWarning: null,
      changeWarning: null,
    })
  })
})
