import { describe, expect, it } from "vitest"

import { testTrial } from "@/lib/data/testTrial"

import {
  type ConfigRow,
  rankConfigRows,
  type Sort,
  tasksByShare,
  troubles,
} from "./configRows"

function row(
  config: string,
  {
    rate = null,
    cost = null,
    trials = 1,
    passed = 0,
    failed = 0,
    ungraded = 0,
    tasksPassingEvery,
    tasks = 0,
  }: {
    rate?: number | null
    cost?: number | null
    trials?: number
    passed?: number
    failed?: number
    ungraded?: number
    /** With `tasks`, gives the row its consistency. */
    tasksPassingEvery?: number
    tasks?: number
  } = {}
): ConfigRow {
  return {
    figures: {
      config,
      averageCostUsd: cost,
      passRate: rate === null ? null : { rate, low: rate, high: rate },
      passed,
      undecided: 0,
      failed,
      errored: 0,
      ungraded,
      warning: null,
      lastBatch: null,
      isOnlyRunning: false,
    },
    trials: Array.from({ length: trials }, () => testTrial()),
    consistency:
      tasksPassingEvery === undefined
        ? undefined
        : {
            config,
            pass: compared(tasksPassingEvery),
            mixed: [],
            fail: compared(tasks - tasksPassingEvery),
            oneRun: [],
            noVerdict: [],
          },
  }
}

const compared = (count: number) =>
  Array.from({ length: count }, (_, task) => ({
    task: `task-${task}`,
    passed: 0,
    graded: 2,
    opens: `trial-${task}`,
  }))

const names = (rows: ConfigRow[]) => rows.map(({ figures }) => figures.config)

describe("rankConfigRows", () => {
  it("breaks a tie by trials and then by name", () => {
    const sort: Sort = { key: "passRate", direction: "descending" }
    const { rated } = rankConfigRows(
      [
        row("b", { rate: 1, trials: 2 }),
        row("low", { rate: 0.5, trials: 9 }),
        row("c", { rate: 1, trials: 5 }),
        row("a", { rate: 1, trials: 2 }),
      ],
      sort
    )

    expect(names(rated)).toEqual(["c", "a", "b", "low"])
  })

  it("keeps a missing value last in both directions", () => {
    const rows = [
      row("free", { rate: 1 }),
      row("dear", { rate: 1, cost: 2 }),
      row("cheap", { rate: 1, cost: 1 }),
    ]

    const up = rankConfigRows(rows, { key: "cost", direction: "ascending" })
    const down = rankConfigRows(rows, { key: "cost", direction: "descending" })

    expect(names(up.rated)).toEqual(["cheap", "dear", "free"])
    expect(names(down.rated)).toEqual(["dear", "cheap", "free"])
  })

  it("ranks tasks by the share that passes, not by their number", () => {
    const { rated } = rankConfigRows(
      [
        row("three-of-ten", { rate: 1, tasksPassingEvery: 3, tasks: 10 }),
        row("two-of-two", { rate: 1, tasksPassingEvery: 2, tasks: 2 }),
      ],
      { key: "tasks", direction: "descending" }
    )

    expect(names(rated)).toEqual(["two-of-two", "three-of-ten"])
  })

  it("ranks a task that ran once with the ones that repeated", () => {
    const once = row("ran-once", { rate: 1, tasksPassingEvery: 0, tasks: 0 })
    once.consistency!.oneRun = compared(2).map((task) => ({
      ...task,
      passed: 1,
      graded: 1,
    }))
    const { rated } = rankConfigRows(
      [row("half", { rate: 1, tasksPassingEvery: 1, tasks: 2 }), once],
      { key: "tasks", direction: "descending" }
    )

    expect(names(rated)).toEqual(["ran-once", "half"])
  })

  it("puts fewer failures first among equal passes", () => {
    const { rated } = rankConfigRows(
      [
        row("more-failed", { rate: 0.5, passed: 4, failed: 6 }),
        row("fewer-failed", { rate: 0.5, passed: 4, failed: 1 }),
        row("most-passed", { rate: 0.5, passed: 5, failed: 9 }),
      ],
      { key: "outcomes", direction: "descending" }
    )

    expect(names(rated)).toEqual(["most-passed", "fewer-failed", "more-failed"])
  })

  it("keeps configs without a pass rate apart, in the sort's order", () => {
    const { rated, unrated } = rankConfigRows(
      [
        row("never-ran", { trials: 9 }),
        row("graded", { rate: 0, trials: 1 }),
        row("broke", { trials: 2 }),
      ],
      { key: "trials", direction: "ascending" }
    )

    expect(names(rated)).toEqual(["graded"])
    expect(names(unrated)).toEqual(["broke", "never-ran"])
  })
})

describe("tasksByShare", () => {
  it("orders by the share of all trials passed, not of the graded ones", () => {
    const trial = (task: string, verdict: "pass" | "fail" | "ungraded") =>
      testTrial({ task, verdict })
    const rows = tasksByShare([
      // 1 of 4, although its one graded trial passed.
      trial("a", "pass"),
      trial("a", "ungraded"),
      trial("a", "ungraded"),
      trial("a", "ungraded"),
      trial("b", "pass"),
      trial("b", "fail"),
      trial("c", "ungraded"),
    ])

    expect(rows.map(({ task }) => task)).toEqual(["c", "a", "b"])
  })
})

describe("troubles", () => {
  it("counts an ungraded agent error once", () => {
    const errored = { status: "agent_error", verdict: "ungraded" } as const

    const found = troubles(row("a", { ungraded: 2 }).figures, [
      testTrial(errored),
      testTrial(errored),
    ])

    expect(found).toEqual(["2 agent errors"])
  })
})
