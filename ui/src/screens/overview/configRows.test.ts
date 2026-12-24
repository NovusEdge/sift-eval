import { describe, expect, it } from "vitest"

import { testTrial } from "@/lib/data/testTrial"

import {
  type ConfigRow,
  CUT_ROWS,
  rankConfigRows,
  shownRows,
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
  const names = (count: number) =>
    Array.from({ length: count }, (_, index) => `task-${index}`)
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
    },
    trials: Array.from({ length: trials }, () => testTrial()),
    consistency:
      tasksPassingEvery === undefined
        ? undefined
        : {
            config,
            tasks,
            passEvery: names(tasksPassingEvery),
            passSometimes: [],
            neverPassed: names(tasks - tasksPassingEvery),
            alwaysFail: [],
            sometimesFail: [],
          },
  }
}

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

describe("shownRows", () => {
  const ranked = (rated: number, unrated: number) => ({
    rated: Array.from({ length: rated }, (_, i) => row(`r${i}`, { rate: 1 })),
    unrated: Array.from({ length: unrated }, (_, i) => row(`u${i}`)),
  })

  it("shows everything and no control for 8 configs", () => {
    const shown = shownRows(ranked(6, 2), CUT_ROWS)

    expect([shown.rated.length, shown.unrated.length]).toEqual([6, 2])
    expect([shown.allLabel, shown.unratedLabel]).toEqual([null, null])
  })

  it("cuts a longer table to its first 8 rows and counts the unrated", () => {
    const rows = ranked(21, 3)
    const shown = shownRows(rows, CUT_ROWS)

    expect(shown.rated).toEqual(rows.rated.slice(0, 8))
    expect(shown.unrated).toEqual([])
    expect(shown.allLabel).toBe("Show all 24 configs")
    expect(shown.unratedLabel).toBe("3 configs have no pass rate")
  })

  it("opens the rated and the unrated apart", () => {
    const rows = ranked(21, 3)
    const all = shownRows(rows, { isAll: true, showsUnrated: true })
    const some = shownRows(rows, { isAll: false, showsUnrated: true })

    expect([all.rated.length, all.unrated.length]).toEqual([21, 3])
    expect(all.allLabel).toBe("Show the first 8")
    expect([some.rated.length, some.unrated.length]).toEqual([8, 3])
  })

  it("folds nothing when no config has a pass rate", () => {
    const shown = shownRows(ranked(0, 9), CUT_ROWS)

    expect(shown.unrated).toHaveLength(9)
    expect([shown.allLabel, shown.unratedLabel]).toEqual([null, null])
  })

  it("needs no show-all control when only unrated rows are folded away", () => {
    const shown = shownRows(ranked(8, 1), CUT_ROWS)

    expect(shown.allLabel).toBeNull()
    expect(shown.unratedLabel).toBe("1 config has no pass rate")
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
