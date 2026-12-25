import { describe, expect, it } from "vitest"

import type { VerdictChange } from "@/lib/api"

import { taskRows, trialsByConfig } from "./rows"

const change = (
  task: string,
  before: string,
  after: string,
  trial_id = "t",
  config_slug = "sonnet"
): VerdictChange => ({ task, config_slug, trial_id, before, after })

describe("taskRows", () => {
  it("counts passes after from what is lost and gained", () => {
    const [row] = taskRows(
      [
        change("a", "pass", "fail", "1"),
        change("a", "pass", "error", "2"),
        change("a", "fail", "pass", "3"),
        change("a", "fail", "ungraded", "4"),
      ],
      [{ task: "a", compared: 36, passing: 23 }]
    )
    expect(row).toMatchObject({
      passes: { compared: 36, before: 23, after: 22, lost: 2, gained: 1 },
    })
  })

  it("has no passes for a preview that counted none by task", () => {
    expect(taskRows([change("a", "pass", "fail")], [])[0].passes).toBeNull()
  })

  it("puts the most changed task first and leaves out unchanged ones", () => {
    const rows = taskRows(
      [
        change("b", "pass", "fail", "1"),
        change("c", "pass", "fail", "1"),
        change("c", "pass", "fail", "2"),
      ],
      [
        { task: "a", compared: 1, passing: 1 },
        { task: "b", compared: 1, passing: 1 },
        { task: "c", compared: 2, passing: 2 },
      ]
    )
    expect(rows.map((row) => row.task)).toEqual(["c", "b"])
  })
})

describe("trialsByConfig", () => {
  it("groups a task's changed trials by config, the most first", () => {
    const groups = trialsByConfig([
      change("a", "pass", "fail", "1", "haiku"),
      change("a", "pass", "fail", "2", "sonnet"),
      change("a", "pass", "fail", "3", "sonnet"),
    ])
    expect(groups.map((g) => [g.config, g.changes.length])).toEqual([
      ["sonnet", 2],
      ["haiku", 1],
    ])
  })
})
