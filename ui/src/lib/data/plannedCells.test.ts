import { describe, expect, it } from "vitest"

import type { BatchProgress } from "@/lib/api"

import { failuresGrid } from "./grid"
import {
  isOutsideBatch,
  plannedCells,
  plannedOfConfig,
  withPlannedConfigs,
} from "./plannedCells"
import { testTrial } from "./testTrial"

const cell = { task: "task-a", config: "glm", trials: 3 }
const inFlight = {
  trial_id: "t-running",
  task: "task-a",
  config: "glm",
  started_at: "2026-12-25T12:05:00Z",
}

function batch(changes: Partial<BatchProgress> = {}): BatchProgress {
  return {
    batch_id: "batch-1",
    name: null,
    state: "running",
    planned: 3,
    started: 2,
    finished: 1,
    started_at: "2026-12-25T12:00:00Z",
    heartbeat_at: "2026-12-25T12:05:50Z",
    ended_at: null,
    jobs: 1,
    grader: null,
    cells: [cell],
    in_flight: [inFlight],
    ...changes,
  }
}

const done = testTrial({ config_slug: "glm" })

describe("plannedCells", () => {
  it("counts what is in flight and what is left after the finished trials", () => {
    const fromAnotherBatch = testTrial({ config_slug: "glm", batch_id: "old" })
    expect(plannedCells([batch()], [done, fromAnotherBatch], {})).toEqual([
      { task: "task-a", config: "glm", running: 1, waiting: 1 },
    ])
  })

  it("counts a trial once when it is finished and still listed in flight", () => {
    const landed = testTrial({ config_slug: "glm", trial_id: "t-running" })
    expect(plannedCells([batch()], [done, landed], {})).toEqual([
      { task: "task-a", config: "glm", running: 0, waiting: 1 },
    ])
  })

  it("has no cell once the trials cover the plan", () => {
    const three = [1, 2, 3, 4].map(() => testTrial({ config_slug: "glm" }))
    expect(plannedCells([batch({ in_flight: [] })], three, {})).toEqual([])
  })

  it("adds up the running batches and leaves out the others", () => {
    const batches = [
      batch(),
      batch({ batch_id: "batch-2", in_flight: [] }),
      batch({ batch_id: "batch-3", state: "stopped" }),
    ]
    expect(plannedCells(batches, [], {})).toEqual([
      { task: "task-a", config: "glm", running: 1, waiting: 5 },
    ])
    expect(plannedCells(batches, [], { batch: "batch-2" })[0].waiting).toBe(3)
    expect(plannedCells(batches, [], { batch: "batch-3" })).toEqual([])
  })

  it("follows the config and task filters", () => {
    expect(plannedCells([batch()], [], { config: "other" })).toEqual([])
    expect(plannedCells([batch()], [], { task: "other" })).toEqual([])
    expect(
      plannedCells([batch()], [], { config: "glm", task: "task-a" })
    ).toHaveLength(1)
  })

  it.each([
    { experiment: "e" },
    { agent: "a" },
    { from: "2026-12-25" },
    { to: "2026-12-25" },
  ])("marks nothing under a filter no unrun trial can meet: %o", (filters) => {
    expect(plannedCells([batch()], [], filters)).toEqual([])
  })
})

describe("planned columns and rows", () => {
  const planned = [
    { task: "task-b", config: "qwen", running: 0, waiting: 1 },
    { task: "task-a", config: "glm", running: 1, waiting: 0 },
    { task: "task-a", config: "aaa", running: 0, waiting: 1 },
  ]

  it("adds up one config's cells over its tasks", () => {
    const more = [...planned, { ...planned[1], task: "task-b", waiting: 2 }]
    expect(plannedOfConfig(more, "glm")).toEqual({ running: 2, waiting: 2 })
    expect(plannedOfConfig(more, "absent")).toEqual({ running: 0, waiting: 0 })
  })

  it("tells a config the filtered batch does not run from one it has yet to finish", () => {
    const onlyBatch = { batch: "batch-1" }
    expect(isOutsideBatch([batch()], onlyBatch, "qwen")).toBe(true)
    expect(isOutsideBatch([batch()], onlyBatch, "glm")).toBe(false)
    expect(isOutsideBatch([batch()], {}, "qwen")).toBe(false)
    const narrowed = { ...onlyBatch, task: "task-b" }
    expect(isOutsideBatch([batch()], narrowed, "qwen")).toBe(true)
    // A finished batch reports no plan, so the missing trials are the evidence, and only
    // while no other filter could be hiding them.
    const finished = [batch({ state: "finished", cells: [] })]
    expect(isOutsideBatch(finished, onlyBatch, "glm")).toBe(true)
    expect(isOutsideBatch(finished, narrowed, "glm")).toBe(false)
  })

  it("puts configs with no trial after the others", () => {
    expect(withPlannedConfigs(["glm"], planned)).toEqual(["glm", "aaa", "qwen"])
  })

  it("gives a planned task and config a row and an empty cell", () => {
    const { rows } = failuresGrid([done], planned)
    expect(rows.map((row) => row.task)).toEqual(["task-a", "task-b"])
    expect(rows[1].cells.map((each) => [each.config, each.trials])).toEqual([
      ["aaa", []],
      ["glm", []],
      ["qwen", []],
    ])
  })
})
