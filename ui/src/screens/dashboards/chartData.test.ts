import { describe, expect, it } from "vitest"

import type { ConfigReport } from "@/lib/api"
import { testTrial } from "@/lib/data/testTrial"

import {
  agentLabels,
  groupTrials,
  markLanes,
  measureDots,
  measureSeries,
  trialGrid,
} from "./chartData"
import type { MeasureId } from "./chartDefinition"

const NO_AGENTS = new Map<string, string>()
const NOTHING_SHAKY = { stale_trials: [], uncertain_trials: [] }

describe("groupTrials", () => {
  it("puts batches in the order they ran, not in the order of their names", () => {
    const trials = [
      testTrial({ batch_id: "a-late", started_at: "2026-12-09T10:00:00Z" }),
      testTrial({ batch_id: "z-early", started_at: "2026-12-02T10:00:00Z" }),
      testTrial({ batch_id: null, started_at: "2026-12-05T10:00:00Z" }),
    ]
    const groups = groupTrials(trials, "batch", NO_AGENTS)
    expect(groups.map(({ key }) => key)).toEqual([
      "z-early",
      "untracked",
      "a-late",
    ])
  })
})

describe("agentLabels", () => {
  it("adds the id only where two agents would read the same", () => {
    const trials = ["one", "two", "three"].map((agent_id) =>
      testTrial({ agent_id })
    )
    const agent = (model: string) => ({
      program: "codex",
      version: "1",
      model,
      trials: 1,
    })
    const agents = { one: agent("m"), two: agent("m"), three: agent("n") }
    const summary = {
      configs: { default: { agents } as unknown as ConfigReport },
    }
    expect([...agentLabels(trials, summary).values()]).toEqual([
      "codex 1 m one",
      "codex 1 m two",
      "codex 1 n",
    ])
  })
})

describe("measureSeries", () => {
  it("leaves out untracked trials and configs without a value", () => {
    const trials = [
      testTrial({ config_slug: "a", cost_usd: 0.2 }),
      testTrial({ config_slug: "a", cost_usd: 0.4 }),
      testTrial({ config_slug: "a", cost_usd: null }),
      testTrial({ config_slug: "b", cost_usd: null }),
      testTrial({ config_slug: "a", cost_usd: 9, batch_id: null }),
    ]
    const points = measureSeries(trials, "average-cost")
    expect(points).toHaveLength(1)
    expect(Object.keys(points[0].configs)).toEqual(["a"])
    expect(points[0].configs.a.rate).toBeCloseTo(0.3)
    expect(points[0].configs.a.trials).toBe(2)
  })
})

describe("measureDots", () => {
  it("draws no dot for a group that is missing one of the measures", () => {
    const trials = [
      testTrial({ task: "a", verdict: "fail", cost_usd: 0.2 }),
      testTrial({ task: "b", cost_usd: null }),
      testTrial({ task: "c", verdict: "error", cost_usd: 0.3 }),
    ]
    const dots = measureDots(
      groupTrials(trials, "task", NO_AGENTS),
      { x: "average-cost", y: "pass-rate" },
      () => "silver",
      { summary: NOTHING_SHAKY, threshold: 0.05 }
    )
    expect(dots).toMatchObject([
      { config: "a", color: "silver", x: 0.2, y: 0, trials: 1 },
    ])
  })

  it("gives the trial count once where it is a measure", () => {
    const groups = groupTrials([testTrial({})], "task", NO_AGENTS)
    const countBeside = (x: MeasureId, y: MeasureId) =>
      measureDots(groups, { x, y }, () => "silver", {
        summary: NOTHING_SHAKY,
        threshold: 0.05,
      })[0].trials
    expect(countBeside("trials", "pass-rate")).toBeUndefined()
    expect(countBeside("failures", "trials")).toBeUndefined()
    expect(countBeside("failures", "pass-rate")).toBe(1)
  })

  it("keeps the graded count where the trial count beside a pass rate is larger", () => {
    const trials = [
      testTrial({ task: "all graded" }),
      testTrial({ task: "one error" }),
      testTrial({ task: "one error", verdict: "error" }),
    ]
    const gradedIn = (x: MeasureId, y: MeasureId) =>
      measureDots(
        groupTrials(trials, "task", NO_AGENTS),
        { x, y },
        () => "silver",
        { summary: NOTHING_SHAKY, threshold: 0.05 }
      ).map(({ graded }) => graded)
    expect(gradedIn("trials", "pass-rate")).toEqual([undefined, 1])
    expect(gradedIn("pass-rate", "trials")).toEqual([undefined, 1])
    expect(gradedIn("trials", "failures")).toEqual([undefined, undefined])
  })

  it("warns about a shaky pass rate on either axis, and about no other measure", () => {
    const undecided = testTrial({ task: "undecided", verdict: "uncertain" })
    const trials = [
      testTrial({ task: "few" }),
      ...[1, 2, 3].map(() => testTrial({ task: "solid" })),
      ...[1, 2, 3].map(() => testTrial({ task: "undecided" })),
      undecided,
    ]
    const summary = { stale_trials: [], uncertain_trials: [undecided] }
    const warnedBy = (x: MeasureId, y: MeasureId, threshold: number) =>
      measureDots(
        groupTrials(trials, "task", NO_AGENTS),
        { x, y },
        () => "silver",
        { summary, threshold }
      )
        .filter(({ warning }) => warning)
        .map(({ config }) => config)

    expect(warnedBy("trials", "pass-rate", 0.05)).toEqual(["few", "undecided"])
    expect(warnedBy("pass-rate", "trials", 0.05)).toEqual(["few", "undecided"])
    // One undecided trial out of four moves the rate by 25 points.
    expect(warnedBy("trials", "pass-rate", 0.3)).toEqual(["few"])
    expect(warnedBy("trials", "failures", 0.05)).toEqual([])
  })
})

describe("trialGrid", () => {
  it("groups by any two fields and returns the trials unchanged", () => {
    const early = testTrial({
      task: "a",
      batch_id: "z",
      started_at: "2026-12-01T10:00:00Z",
    })
    const late = testTrial({
      task: "b",
      batch_id: "y",
      started_at: "2026-12-08T10:00:00Z",
      verdict: "fail",
    })
    const { columns, rows } = trialGrid(
      [early, late],
      "task",
      "batch",
      NO_AGENTS
    )
    expect(columns.map(({ key }) => key)).toEqual(["z", "y"])
    const trialsIn = rows.map(({ task, cells }) => ({
      task,
      cells: cells.map(({ trials }) => trials),
    }))
    expect(trialsIn).toEqual([
      { task: "b", cells: [[], [late]] },
      { task: "a", cells: [[early], []] },
    ])
  })
})

describe("markLanes", () => {
  it("moves a mark off the line only while it would cover another", () => {
    expect(markLanes([0, 1, 2, 10], 5)).toEqual([0, 1, -1, 0])
  })

  it("uses the lane with the most room when all are taken", () => {
    expect(markLanes([0, 1, 2, 3, 4, 5, 6], 100)).toEqual([
      0, 1, -1, 2, -2, 0, 1,
    ])
  })
})
