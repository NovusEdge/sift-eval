import { describe, expect, it } from "vitest"

import { newTaskRows, noKnownGoodRow, nothingDoneRow } from "./testRows"

describe("nothingDoneRow", () => {
  it("takes a fail for the good answer and a pass for the bad one", () => {
    const row = (effect: "fails" | "passes") =>
      nothingDoneRow({ task: "t1", effect, says: "" })
    expect(row("fails")).toMatchObject({ verdict: "fail", tone: "good" })
    expect(row("passes")).toMatchObject({ verdict: "pass", tone: "bad" })
  })

  it("gives the reason when it is not known, and none before a try", () => {
    const said = nothingDoneRow({
      task: "t1",
      effect: "not_known",
      says: "it could not be graded",
    })
    expect(said.text).toBe("Not known: it could not be graded.")
    expect(nothingDoneRow(null).text).toBe("Not tried yet.")
  })
})

describe("noKnownGoodRow", () => {
  const subject = { task: "t1", grader: "default" }

  it("warns only when no known run has to pass", () => {
    const without = { hidden_tests: { ...subject, has_known_good: false } }
    const having = { hidden_tests: { ...subject, has_known_good: true } }
    expect(noKnownGoodRow(without)?.text).toMatch(/^Not checked: t1 /)
    expect(noKnownGoodRow(having)).toBeNull()
    expect(noKnownGoodRow({ hidden_tests: null })).toBeNull()
  })
})

describe("newTaskRows", () => {
  it("shows a patch that does not pass as bad, with why", () => {
    const [, reference] = newTaskRows({
      trials: 2,
      remaining: 0,
      allowed_at: "2026-12-26T10:00:00Z",
      nothing_done: { task: "mul", effect: "fails", says: "" },
      reference: { task: "mul", effect: "fails", says: "'tests' answers fail" },
    })
    expect(reference).toMatchObject({ verdict: "fail", tone: "bad" })
    expect(reference.text).toContain("'tests' answers fail")
  })
})
