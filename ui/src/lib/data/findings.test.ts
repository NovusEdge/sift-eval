import { describe, expect, it } from "vitest"

import type { CheckTally, Summary, TrialListItem } from "../api"
import { findFindings, findingsNote } from "./findings"
import { testTrial } from "./testTrial"

/** `count` trials of one cell. */
const cell = (
  task: string,
  config: string,
  verdict: TrialListItem["verdict"],
  count: number,
  fields: Partial<TrialListItem> = {}
) =>
  Array.from({ length: count }, () =>
    testTrial({ task, config_slug: config, verdict, ...fields })
  )

/** A summary with only the tallies the rules read: [check, config, task, tally]. */
function summaryOf(
  ...rows: [string, string, string, Partial<CheckTally>][]
): Pick<Summary, "configs"> {
  const configs: Record<
    string,
    { checks: Record<string, { tasks: Record<string, object> }> }
  > = {}
  const failed: Record<string, number> = {}
  const failedOnTask: Record<string, Record<string, { fail: number }>> = {}
  for (const [check, config, task, tally] of rows) {
    configs[config] ??= { checks: {} }
    configs[config].checks[check] ??= { tasks: {} }
    configs[config].checks[check].tasks[task] = {
      ran: 3,
      fail: 0,
      uncertain: 0,
      error: 0,
      ...tally,
    }
    failed[config] = (failed[config] ?? 0) + (tally.fail ?? 0)
    failedOnTask[config] ??= {}
    const onTask = (failedOnTask[config][task] ??= { fail: 0 })
    onTask.fail += tally.fail ?? 0
  }
  for (const [slug, report] of Object.entries(configs)) {
    Object.assign(report, {
      counts: { fail: failed[slug] },
      tasks: failedOnTask[slug],
    })
  }
  return { configs } as unknown as Pick<Summary, "configs">
}

const NO_CHECKS = summaryOf()

const statements = (trials: TrialListItem[], summary = NO_CHECKS) =>
  findFindings(trials, summary).map((finding) => finding.statement)

describe("no verdict", () => {
  it("names a config that never got one, then a task the other configs never got one for", () => {
    const trials = [
      ...cell("a", "broken", "ungraded", 2, { status: "infra_error" }),
      ...cell("a", "ok", "pass", 3),
      ...cell("b", "ok", "error", 2),
      ...cell("b", "broken", "ungraded", 1, { status: "infra_error" }),
    ]
    const findings = findFindings(
      trials,
      summaryOf(["unit_tests", "ok", "b", { error: 2 }])
    )
    expect(
      findings.map(({ statement, detail, tag }) => [statement, detail, tag])
    ).toEqual([
      [
        "broken never got a verdict",
        "3 of 3 trials, 3 infra errors",
        { check: null, text: "infra error 3" },
      ],
      [
        "b never got a verdict",
        "2 of 2 trials",
        { check: "unit_tests", text: "could not grade 2" },
      ],
    ])
  })
})

describe("tasks and cells", () => {
  it("says a task never passes, or that half the configs never pass it", () => {
    const trials = [
      ...cell("never", "x", "fail", 2),
      ...cell("never", "y", "uncertain", 1),
      ...cell("half", "x", "fail", 3),
      ...cell("half", "y", "pass", 3),
      // Without this x would pass nothing and have a finding of its own.
      ...cell("other", "x", "pass", 1),
    ]
    expect(findFindings(trials, NO_CHECKS)).toMatchObject([
      {
        statement: "half: 1 of 2 configs never passes it",
        detail: "3 of 6 passed",
      },
      {
        statement: "never never passes",
        detail: "0 of 3 passed, under 2 configs",
      },
    ])
  })

  it("does not rest half the configs on one failed trial", () => {
    const trials = [...cell("a", "x", "fail", 1), ...cell("a", "y", "pass", 2)]
    expect(statements(trials)).toEqual([])
  })

  it("does not say undecided trials failed", () => {
    const trials = [
      ...cell("a", "x", "uncertain", 3),
      ...["p", "q", "r"].flatMap((config) => cell("a", config, "pass", 1)),
      ...cell("other", "x", "pass", 1),
    ]
    expect(statements(trials)).toEqual(["a: x never passes"])
  })

  it("names a config that passes nothing while others pass", () => {
    const trials = ["a", "b"].flatMap((task) => [
      ...cell(task, "z", "fail", 3),
      ...["p", "q", "r"].flatMap((config) => cell(task, config, "pass", 3)),
    ])
    expect(findFindings(trials, NO_CHECKS)).toMatchObject([
      {
        id: "config:z",
        statement: "z never passes",
        detail: "0 of 6 passed, on 2 tasks",
      },
    ])
  })

  it("leaves a config that never got a verdict out of a task's trials", () => {
    const trials = [
      ...cell("a", "broken", "ungraded", 4),
      ...cell("a", "x", "fail", 3),
    ]
    const task = findFindings(trials, NO_CHECKS).find(
      (finding) => finding.id === "task:a"
    )
    expect(task?.notPassed).toHaveLength(3)
  })

  it("does not name the config when only one is shown", () => {
    expect(findFindings(cell("a", "x", "fail", 3), NO_CHECKS)).toMatchObject([
      { statement: "a never passes", detail: "0 of 3 passed" },
    ])
  })

  it("merges a task's failing cells of configs that pass elsewhere", () => {
    const trials = [
      ...cell("a", "x", "fail", 3),
      ...cell("a", "y", "fail", 3),
      ...["p", "q", "r", "s"].flatMap((config) => cell("a", config, "pass", 1)),
      ...["x", "y"].flatMap((config) => cell("other", config, "pass", 1)),
      // Fails everything it tried, so it is a finding about z and not about this task.
      ...cell("a", "z", "fail", 3),
    ]
    expect(findFindings(trials, NO_CHECKS)).toMatchObject([
      {
        statement: "a: x and y fail every time",
        cells: [
          { task: "a", config: "x" },
          { task: "a", config: "y" },
        ],
      },
      { statement: "z never passes" },
    ])
  })

  it("is silent about two trials", () => {
    const trials = [
      ...cell("a", "x", "fail", 2),
      ...cell("other", "x", "pass", 2),
    ]
    const findings = findFindings(trials, NO_CHECKS)
    expect(findings).toEqual([])
    expect(findingsNote(trials, findings)).toBe(
      "No finding for the 2 failed trials; the table below shows where they are."
    )
  })
})

describe("checks", () => {
  const trials = [
    ...cell("a", "x", "pass", 3),
    ...cell("a", "y", "pass", 2),
    ...cell("a", "y", "fail", 1),
    ...cell("b", "x", "pass", 3),
    ...cell("b", "y", "pass", 2),
    ...cell("b", "y", "fail", 1),
  ]

  it("names the one config or the one task that a check fails on", () => {
    const summary = summaryOf(
      ["guard", "y", "a", { fail: 1, failed_trials: 1 }],
      ["guard", "y", "b", { fail: 1, failed_trials: 1 }],
      ["guard", "x", "a", {}],
      ["lint", "x", "a", { fail: 1 }],
      ["lint", "y", "a", { fail: 1 }],
      ["lint", "x", "b", {}]
    )
    expect(findFindings(trials, summary)).toMatchObject([
      {
        statement: "guard fails only under y",
        detail: "2 of y's 3 failed trials, on a, b",
        tag: { check: "guard", text: "failed 2" },
      },
      { statement: "lint fails only on a" },
    ])
  })

  it("says nothing of a check that ran on one task and one config", () => {
    const summary = summaryOf(["unit_b", "y", "b", { fail: 2 }])
    expect(findFindings(trials, summary)).toEqual([])
  })

  it("leaves out a share it cannot count", () => {
    // No `failed_trials`: `fail` may hold trials that ended in a grading error.
    const summary = summaryOf(
      ["guard", "y", "a", { fail: 4 }],
      ["guard", "x", "a", {}]
    )
    expect(findFindings(trials, summary)).toMatchObject([
      { statement: "guard fails only under y", detail: "on a" },
    ])
  })

  it("does not list the cells of another finding a second time", () => {
    const failing = [
      ...cell("a", "x", "fail", 3),
      ...["p", "q", "r"].flatMap((config) => cell("a", config, "pass", 1)),
      ...cell("other", "x", "pass", 1),
    ]
    const summary = summaryOf(
      ["guard", "x", "a", { fail: 3, failed_trials: 3 }],
      ["guard", "p", "a", {}]
    )
    expect(statements(failing, summary)).toEqual(["a: x fails every time"])
  })

  it("reads only the tasks the filter keeps", () => {
    const summary = summaryOf(
      ["guard", "y", "a", { fail: 2, failed_trials: 2 }],
      ["guard", "y", "b", { fail: 1, failed_trials: 1 }],
      ["guard", "x", "a", {}]
    )
    const ofTaskA = [
      ...cell("a", "x", "pass", 3),
      ...cell("a", "y", "pass", 1),
      ...cell("a", "y", "fail", 2),
    ]
    expect(findFindings(ofTaskA, summary, { task: "a" })).toMatchObject([
      {
        statement: "guard fails only under y",
        detail: "2 of y's 2 failed trials, on a",
        cells: [{ task: "a", config: "y" }],
        tag: { check: "guard", text: "failed 2" },
      },
    ])
  })
})

it("puts the finding with the most trials not passed first, then by kind", () => {
  const trials = [
    ...cell("small", "x", "fail", 3),
    ...cell("big", "x", "fail", 5),
    ...cell("silent", "x", "error", 3),
    ...cell("fine", "x", "pass", 3),
  ]
  expect(statements(trials)).toEqual([
    "big never passes",
    "silent never got a verdict",
    "small never passes",
  ])
  const findings = findFindings(trials, NO_CHECKS)
  expect(findingsNote(trials, findings)).toBe("The other task: 3 of 3 passed.")
})
