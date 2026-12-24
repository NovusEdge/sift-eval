import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { decisionsByLine, openTicks, undecidedLines } from "./data/undecided"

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

describe("the decision store", () => {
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
})
