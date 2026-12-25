import { describe, expect, it } from "vitest"

import type {
  CoveringDecision,
  DecisionList,
  ListedDecision,
  UndecidedReport,
  VerdictCounts,
} from "@/lib/api"

import {
  coveredLines,
  decisionOnLine,
  decisionProgress,
  linesOnScreen,
  linesUnderDecided,
  openTicks,
  printable,
  printableCode,
  rangeBetween,
  undecidedLines,
  withDecision,
  withoutDecision,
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
    const settledHere = new Map(settled.map((behaviour) => [behaviour, 5]))
    return linesOnScreen(lines, decided, settledHere).map(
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

  it("keeps a line that was decided in some tasks in its place once decided in all", () => {
    const byFile = decision("tool:Bash", { source: "file", tasks: ["a"] })
    const before = undecidedLines(
      report(
        { a: { "tool:Edit": 5 }, b: { "tool:Bash": 3 } },
        { a: { "tool:Bash": 10 } },
        [byFile]
      )
    )
    // Its decided part is listed apart while the rest is open.
    const open = linesOnScreen(before.lines, before.decided, new Map())
    expect(linesUnderDecided(before.lines, open, before.decided)).toMatchObject(
      [{ behaviour: "tool:Bash", trials: 10 }]
    )

    const after = undecidedLines(
      report(
        { a: { "tool:Edit": 5 }, b: {} },
        { a: { "tool:Bash": 10 }, b: { "tool:Bash": 3 } },
        [byFile, decision("tool:Bash")]
      )
    )
    const settledHere = new Map([["tool:Bash", 3]])
    const held = linesOnScreen(after.lines, after.decided, settledHere)
    expect(held.map((line) => [line.behaviour, line.trials])).toEqual([
      ["tool:Edit", 5],
      ["tool:Bash", 13],
    ])
    expect(linesUnderDecided(after.lines, held, after.decided)).toEqual([])
  })
})

describe("printable", () => {
  it("escapes what could make one name pass for another", () => {
    expect(printable("gpj\u202e.exe")).toBe("gpj\\u202e.exe")
    expect(printable("a\\u202e")).toBe("a\\\\u202e")
    expect(printable("a\u00a0b")).toBe("a\\u00a0b")
    expect(printable("Bash\ufe0f\u3164\u2800")).toBe(
      "Bash\\ufe0f\\u3164\\u2800"
    )
    expect(printable("caf\u00e9  notes.md")).toBe("caf\u00e9  notes.md")
  })

  it("leaves a command's lines and backslashes as written", () => {
    expect(printableCode("a \\.\n\tb\u202e\u200b\r")).toBe(
      "a \\.\n\tb\\u202e\\u200b\\r"
    )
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

describe("coveredLines", () => {
  it("counts a behaviour once across tasks, and each task's trials", () => {
    const row = (task: string, behaviour: string, trials: number) => ({
      task,
      behaviour,
      trials,
    })
    const { behaviours, trials } = coveredLines([
      row("a", "file:app/x.py", 3),
      row("b", "file:app/x.py", 4),
      row("a", "file:app/y.py", 2),
    ])
    expect([...behaviours]).toEqual(["file:app/x.py", "file:app/y.py"])
    expect(trials).toBe(9)
  })
})

describe("rangeBetween", () => {
  const shown = ["a", "b", "c", "d"]

  it("takes both ends and what is between, in either direction", () => {
    expect(rangeBetween(shown, "b", "d")).toEqual(["b", "c", "d"])
    expect(rangeBetween(shown, "d", "b")).toEqual(["b", "c", "d"])
  })

  it("takes only the clicked line when the other end is no longer shown", () => {
    expect(rangeBetween(shown, "gone", "c")).toEqual(["c"])
    expect(rangeBetween(shown, null, "c")).toEqual(["c"])
  })
})

describe("decisionOnLine", () => {
  const line = { behaviour: "file:app/x.py" }
  const pattern = decision("file:app/**", { match: "pattern" })

  it("settles a line by a saved pattern, after the line's own decision", () => {
    const own = decision("file:app/x.py")
    expect(decisionOnLine(line, [pattern])).toBe(pattern)
    expect(decisionOnLine(line, [pattern, own])).toBe(own)
  })

  it("leaves a line open under a pattern for some tasks, or a stale one", () => {
    expect(decisionOnLine(line, [{ ...pattern, tasks: ["a"] }])).toBeNull()
    expect(decisionOnLine(line, [{ ...pattern, stale: true }])).toBeNull()
  })
})

const listed = (
  behaviour: string,
  extra: Partial<ListedDecision> = {}
): ListedDecision => ({ ...decision(behaviour), stale: false, ...extra })

const listOf = (...decisions: ListedDecision[]): DecisionList => ({
  grader: "default",
  decisions_file: "default.toml",
  saved_decisions_file: "default.saved.toml",
  decisions,
})

describe("the decision list after a save or an undo", () => {
  it("replaces the first decision for a behaviour with the second", () => {
    const list = listOf(listed("tool:Bash"))
    const { decisions } = withDecision(list, {
      behaviour: "tool:Bash",
      match: "exact",
      check: "lint_clean",
    })
    expect(decisions).toMatchObject([{ check: "lint_clean" }])
    expect(decisions[0]).not.toHaveProperty("ignored")
  })

  it("never drops a decision that only the hand-edited file holds", () => {
    const byHand = listed("tool:Bash", { source: "file" })
    const list = listOf(byHand, listed("tool:Bash"))
    const removed = { behaviour: "tool:Bash", match: "exact" } as const
    expect(withoutDecision(list, removed).decisions).toEqual([byHand])
  })
})

describe("openTicks", () => {
  it("leaves only the refused line of a batch ticked", () => {
    const ticked = new Set(["tool:Bash", "tool:Edit", "tool:Grep", "gone"])
    const onLine = new Map([
      ["tool:Bash", decision("tool:Bash")],
      ["tool:Edit", null],
      ["tool:Grep", decision("tool:Grep")],
    ])
    expect([...openTicks(ticked, onLine)]).toEqual(["tool:Edit"])
  })
})
