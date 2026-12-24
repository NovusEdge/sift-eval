import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { decisionProgress, undecidedLines } from "./data/undecided"

let store: typeof import("./undecidedFixtures")

// The store lives in the module, so each test loads its own.
beforeEach(async () => {
  vi.resetModules()
  vi.stubGlobal("location", { search: "?fixtures=1" })
  store = await import("./undecidedFixtures")
})

afterEach(() => vi.unstubAllGlobals())

const openBehaviours = () =>
  undecidedLines(store.fixtureUndecided({})).lines.map((line) => line.behaviour)

describe("the sample data", () => {
  it("has 14 undecided lines, 2 incomplete reasons and 2 of 16 decided", () => {
    const report = store.fixtureUndecided({})
    const { lines, incomplete } = undecidedLines(report)
    const { decisions } = store.fixtureDecisions()

    expect(lines).toHaveLength(14)
    expect(incomplete).toHaveLength(2)
    expect(decisionProgress(report, lines, decisions)).toEqual({
      decided: 2,
      total: 16,
    })
  })
})

describe("the decision store", () => {
  it("takes a saved line off the next list and brings it back", () => {
    store.saveFixtureDecision({ behaviour: "tool:Bash", ignored: true })
    expect(openBehaviours()).not.toContain("tool:Bash")

    store.removeFixtureDecision({ behaviour: "tool:Bash", match: "exact" })
    expect(openBehaviours()).toContain("tool:Bash")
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
