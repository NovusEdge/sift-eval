import { describe, expect, it } from "vitest"

import type {
  CoveringDecision,
  UndecidedReport,
  VerdictCounts,
} from "@/lib/api"

import {
  decisionProgress,
  linesOnScreen,
  printable,
  undecidedLines,
} from "./undecided"

const counts = (pass: number, fail = 0): VerdictCounts => ({
  pass,
  fail,
  uncertain: 0,
  error: 0,
  ungraded: 0,
})

type Trials = Record<string, number>

const rows = (behaviours: Trials) =>
  Object.entries(behaviours).map(([behaviour, trials]) => ({
    behaviour,
    trials,
    verdicts: counts(trials - 1, 1),
  }))

function report(
  tasks: Record<string, Trials>,
  decided: Record<string, Trials> = {},
  decisions: CoveringDecision[] = [decision("file:app/**")]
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
          undecided: rows(behaviours),
          decided: rows(decided[task] ?? {}).map((row) => ({
            ...row,
            decisions,
          })),
        },
      ])
    ),
    incomplete_dirs: 0,
    unused_decisions: [],
    stale_decisions: [],
    custom_ignore_globs: [],
  }
}

function decision(
  behaviour: string,
  extra: Partial<CoveringDecision> = {}
): CoveringDecision {
  return {
    behaviour,
    match: "exact",
    ignored: true,
    source: "saved",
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

  it("merges a decided behaviour across tasks, naming each decision once", () => {
    const pattern = decision("file:app/**", {
      match: "pattern",
      source: "file",
    })
    const { decided } = undecidedLines(
      report(
        { a: {}, b: {} },
        { a: { "file:app/x": 3 }, b: { "file:app/x": 4 } },
        [pattern]
      )
    )
    expect(decided).toMatchObject([
      { behaviour: "file:app/x", trials: 7, verdicts: counts(5, 2) },
    ])
    expect(decided[0].decisions).toEqual([pattern])
  })
})

describe("linesOnScreen", () => {
  const onScreen = (decisions: CoveringDecision[], settled: string[]) => {
    const { lines, decided } = undecidedLines(
      report({ a: { "tool:Edit": 2 } }, { a: { "tool:Bash": 5 } }, decisions)
    )
    return linesOnScreen(lines, decided, new Set(settled)).map(
      (line) => line.behaviour
    )
  }

  it("keeps the place of a line settled during this visit, and of no other", () => {
    const saved = [decision("tool:Bash")]
    expect(onScreen(saved, ["tool:Bash"])).toEqual(["tool:Bash", "tool:Edit"])
    expect(onScreen(saved, [])).toEqual(["tool:Edit"])
  })

  it("lets a line go once only a decision the UI cannot undo covers it", () => {
    const pattern = decision("tool:*", { match: "pattern", source: "file" })
    expect(onScreen([pattern], ["tool:Bash"])).toEqual(["tool:Edit"])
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
  it("counts lines, and one still open in some task as open", () => {
    const { lines, decided } = undecidedLines(
      report(
        { a: { "tool:Edit": 1 }, b: {} },
        { a: { "file:app/x": 1 }, b: { "file:app/y": 1, "tool:Edit": 1 } }
      )
    )
    expect(decisionProgress(lines, decided)).toEqual({ decided: 2, total: 3 })
  })

  it("gives no figure with no lines", () => {
    expect(decisionProgress([], [])).toBeNull()
  })
})
