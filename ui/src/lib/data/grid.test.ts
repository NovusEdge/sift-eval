import { expect, it } from "vitest"

import { failuresGrid } from "./grid"
import { testTrial } from "./testTrial"

it("puts the worst task first, breaks ties by name, and ungraded tasks last", () => {
  const { rows } = failuresGrid([
    testTrial({ task: "ungraded", verdict: "ungraded" }),
    testTrial({ task: "solid", verdict: "pass" }),
    testTrial({ task: "tie-b", verdict: "fail" }),
    testTrial({ task: "tie-b", verdict: "pass" }),
    testTrial({ task: "tie-a", verdict: "uncertain" }),
    testTrial({ task: "tie-a", verdict: "pass" }),
    testTrial({ task: "worst", verdict: "fail" }),
  ])
  expect(rows.map((row) => row.task)).toEqual([
    "worst",
    "tie-a",
    "tie-b",
    "solid",
    "ungraded",
  ])
})

it("lists a cell's trials in the order they ran, and keeps empty cells", () => {
  const { configs, rows } = failuresGrid([
    testTrial({ verdict: "fail", started_at: "2026-12-03T00:00:00Z" }),
    testTrial({ verdict: "pass", started_at: "2026-12-01T00:00:00Z" }),
    testTrial({ verdict: "uncertain", started_at: "2026-12-02T00:00:00Z" }),
    testTrial({ task: "task-b", config_slug: "careful" }),
  ])
  expect(configs).toEqual(["careful", "default"])
  const row = rows.find((r) => r.task === "task-a")
  expect(row?.cells.map((c) => c.trials.map((t) => t.verdict))).toEqual([
    [],
    ["pass", "uncertain", "fail"],
  ])
  expect(row?.cells.map((c) => c.passed)).toEqual([0, 1])
})
