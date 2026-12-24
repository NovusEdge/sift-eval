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
    expect(row.lastBatch?.warning).toEqual({
      reasons: [{ reason: "stale", count: 2 }],
      shakyTrials: 2,
    })
  })

  it("warns about the change when the batch before has too few trials", () => {
    const trials = [...batchOf("b1", 1).slice(0, 2), ...batchOf("b2", 3)]
    const [row] = agentRows(trials, trials, NOTHING_SHAKY, THRESHOLD)
    expect(row.warning).toBeNull()
    expect(row.lastBatch?.warning?.reasons.map(({ count }) => count)).toEqual([
      2,
    ])
  })

  it("warns about the rate alone when the change holds either way", () => {
    const earlier = batchOf("b1", 1)
    const trials = [...earlier, ...batchOf("b2", 3)]
    const summary = { ...NOTHING_SHAKY, stale_trials: earlier.slice(0, 1) }
    const [row] = agentRows(trials, trials, summary, THRESHOLD)
    expect(row.lastBatch?.warning).toBeNull()
    expect(row.warning?.reasons).toEqual([{ reason: "stale", count: 1 }])
  })
})
