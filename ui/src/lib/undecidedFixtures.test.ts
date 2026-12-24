import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import {
  decisionProgress,
  decisionsByLine,
  openTicks,
  undecidedLines,
} from "./data/undecided"

let store: typeof import("./undecidedFixtures")

// The store lives in the module, so each test loads its own.
beforeEach(async () => {
  vi.resetModules()
  vi.stubGlobal("location", { search: "?fixtures=1" })
  store = await import("./undecidedFixtures")
})

afterEach(() => vi.unstubAllGlobals())

const sampleLines = (filters = {}) =>
  undecidedLines(store.fixtureUndecided(filters))

const behaviours = (lines: { behaviour: string }[]) =>
  lines.map((line) => line.behaviour)

describe("the sample data", () => {
  it("counts the lines a pattern covers one by one, under a filter too", () => {
    const covered = sampleLines().decided.filter((line) =>
      line.behaviour.startsWith("file:app/models/")
    )
    expect(covered).not.toHaveLength(0)
    for (const line of covered) {
      expect(line.decisions).toMatchObject([
        { behaviour: "file:app/models/**" },
      ])
    }

    const { lines, decided } = sampleLines({ since: "2026-12-20T00:00:00Z" })
    expect(decisionProgress(lines, decided)).toEqual({
      decided: decided.length,
      total: lines.length + decided.length,
    })
    expect(decided.length).toBeGreaterThan(0)
  })
})

describe("the decision store", () => {
  it("gives a saved line as decided, and as open again once undone", () => {
    const trials = sampleLines().lines.find(
      (line) => line.behaviour === "tool:Bash"
    )?.trials

    store.saveFixtureDecision({ behaviour: "tool:Bash", ignored: true })
    expect(behaviours(sampleLines().lines)).not.toContain("tool:Bash")
    expect(sampleLines().decided).toContainEqual(
      expect.objectContaining({ behaviour: "tool:Bash", trials })
    )

    store.removeFixtureDecision({ behaviour: "tool:Bash", match: "exact" })
    expect(behaviours(sampleLines().lines)).toContain("tool:Bash")
    expect(behaviours(sampleLines().decided)).not.toContain("tool:Bash")
  })

  it("replaces the first decision for a behaviour with the second", () => {
    store.saveFixtureDecision({ behaviour: "tool:Bash", ignored: true })
    store.saveFixtureDecision({ behaviour: "tool:Bash", check: "lint_clean" })

    const own = store
      .fixtureDecisions()
      .decisions.filter((decision) => decision.behaviour === "tool:Bash")
    expect(own).toMatchObject([{ check: "lint_clean" }])
    expect(own[0]).not.toHaveProperty("ignored")
  })

  it("leaves only the refused line of a batch ticked", () => {
    vi.stubGlobal("location", { search: "?fixtures=1&fail=tool:Edit" })
    const { lines } = sampleLines()
    const ticked = new Set(["tool:Bash", "tool:Edit", "tool:Grep", "gone"])
    for (const behaviour of ticked) {
      try {
        store.saveFixtureDecision({ behaviour, ignored: true })
      } catch {
        // The one refused.
      }
    }

    const onLine = decisionsByLine(lines, store.fixtureDecisions().decisions)
    expect([...openTicks(ticked, onLine)]).toEqual(["tool:Edit"])
  })

  it("covers with a pattern what it then decides, and one Undo brings all back", () => {
    const before = behaviours(sampleLines().lines)
    const covered = store
      .fixtureCoverage("tool:*")
      .covered.map((row) => row.behaviour)
    expect(covered.length).toBeGreaterThan(0)

    store.saveFixtureDecision({
      behaviour: "tool:*",
      match: "pattern",
      ignored: true,
    })
    expect(behaviours(sampleLines().lines)).toEqual(
      before.filter((behaviour) => !covered.includes(behaviour))
    )

    store.removeFixtureDecision({ behaviour: "tool:*", match: "pattern" })
    expect(behaviours(sampleLines().lines)).toEqual(before)
  })

  it("refuses to remove a decision that only the hand-edited file holds", () => {
    const remove = () =>
      store.removeFixtureDecision({
        behaviour: "file:app/models/**",
        match: "pattern",
      })
    expect(remove).toThrow(
      expect.objectContaining({ status: 404, code: "decision_not_found" })
    )
    expect(store.fixtureDecisions().decisions).toHaveLength(4)
  })
})
