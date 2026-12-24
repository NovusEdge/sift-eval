import { describe, expect, it } from "vitest"

import type { ListedDecision, UndecidedReport, VerdictCounts } from "@/lib/api"

import { decisionProgress, printable, undecidedLines } from "./undecided"

const counts = (pass: number, fail = 0): VerdictCounts => ({
  pass,
  fail,
  uncertain: 0,
  error: 0,
  ungraded: 0,
})

function report(
  tasks: Record<string, Record<string, number>>,
  unused: string[] | null = []
): UndecidedReport {
  return {
    suite: "s",
    grader: "default",
    decisions_file: "default.toml",
    tasks: Object.fromEntries(
      Object.entries(tasks).map(([task, behaviours]) => [
        task,
        {
          trials: 10,
          verdicts: counts(10),
          undecided: Object.entries(behaviours).map(([behaviour, trials]) => ({
            behaviour,
            trials,
            verdicts: counts(trials - 1, 1),
          })),
        },
      ])
    ),
    incomplete_dirs: 0,
    unused_decisions: unused,
    stale_decisions: [],
    custom_ignore_globs: [],
  }
}

function decision(
  behaviour: string,
  extra: Partial<ListedDecision> = {}
): ListedDecision {
  return {
    behaviour,
    match: "exact",
    ignored: true,
    source: "saved",
    stale: false,
    ...extra,
  }
}

describe("undecidedLines", () => {
  it("merges a behaviour across tasks and sorts ties by name", () => {
    const { lines, incomplete, trialCount } = undecidedLines(
      report({
        a: { "tool:Edit": 3, "file:x": 5, "incomplete record: cut": 1 },
        b: { "tool:Edit": 4, "tool:Bash": 5 },
      })
    )
    expect(lines.map((line) => [line.behaviour, line.trials])).toEqual([
      ["tool:Edit", 7],
      ["file:x", 5],
      ["tool:Bash", 5],
    ])
    expect(lines[0].verdicts).toEqual(counts(5, 2))
    expect(lines[0].tasks.map((task) => task.task)).toEqual(["b", "a"])
    expect(incomplete.map((line) => line.name)).toEqual(["cut"])
    expect(trialCount).toBe(20)
  })
})

describe("printable", () => {
  it("escapes what could make one name pass for another", () => {
    expect(printable("gpj\u202e.exe")).toBe("gpj\\u202e.exe")
    expect(printable("a\\u202e")).toBe("a\\\\u202e")
    expect(printable("a\u00a0b")).toBe("a\\u00a0b")
    expect(printable("caf\u00e9  notes.md")).toBe("caf\u00e9  notes.md")
  })
})

describe("decisionProgress", () => {
  const list = report({ a: { "tool:Bash": 2, "tool:Edit": 1 } }, ["file:old"])
  const { lines } = undecidedLines(list)

  it("leaves out stale, unused and still-open decisions", () => {
    const decisions = [
      decision("tool:Read"),
      decision("tool:Read", { match: "pattern", source: "file" }),
      decision("tool:Glob", { stale: true }),
      decision("file:old"),
      decision("tool:Edit", { tasks: ["a"] }),
    ]
    expect(decisionProgress(list, lines, decisions)).toEqual({
      decided: 1,
      total: 3,
    })
  })

  it("counts a line settled in place as decided, not as open", () => {
    const decisions = [decision("tool:Read"), decision("tool:Bash")]
    expect(decisionProgress(list, lines, decisions)).toEqual({
      decided: 2,
      total: 3,
    })
  })

  it("gives no figure under a filter or with nothing to count", () => {
    expect(decisionProgress(report({}, null), [], [])).toBeNull()
    expect(decisionProgress(report({}), [], [])).toBeNull()
  })
})
