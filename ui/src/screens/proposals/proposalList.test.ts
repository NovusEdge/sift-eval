import { describe, expect, it } from "vitest"

import type { ProposalEntry } from "@/lib/api"

import { groupProposals, listEffect, rowMeta } from "./proposalList"

const entry = (changes: Partial<ProposalEntry> = {}): ProposalEntry => ({
  id: "p1",
  created_at: "2026-12-25T10:00:00Z",
  updated_at: "2026-12-25T10:00:00Z",
  agent: "claude-code 2.1.355",
  state: "open",
  reason: "why",
  paths: ["graders/default.toml"],
  revisions: 1,
  compared: 399,
  verdict_changes: 0,
  pass_to_fail: 0,
  fail_to_pass: 0,
  ...changes,
})

describe("groupProposals", () => {
  it("keeps the server's order inside each of the three groups", () => {
    const groups = groupProposals([
      entry({ id: "a", state: "withdrawn" }),
      entry({ id: "b", state: "sent_back" }),
      entry({ id: "c" }),
      entry({ id: "d", state: "accepted" }),
    ])
    expect(groups.waiting.map((e) => e.id)).toEqual(["c"])
    expect(groups.sentBack.map((e) => e.id)).toEqual(["b"])
    expect(groups.closed.map((e) => e.id)).toEqual(["a", "d"])
  })
})

describe("listEffect", () => {
  it("says which way verdicts move, and of how many", () => {
    expect(
      listEffect(entry({ verdict_changes: 75, pass_to_fail: 75 }))
    ).toEqual({ title: "75 pass to fail", basis: "of 399 trials compared" })
    expect(
      listEffect(
        entry({ verdict_changes: 3, pass_to_fail: 2, fail_to_pass: 1 })
      ).title
    ).toBe("2 pass to fail, 1 fail to pass")
    expect(listEffect(entry({ verdict_changes: 4 })).title).toBe(
      "4 verdict changes"
    )
  })

  it("claims no effect that was not measured", () => {
    expect(listEffect(entry({ verdict_changes: null }))).toEqual({
      title: "Effect not known",
    })
    expect(listEffect(entry({ compared: 0 })).title).toBe("Effect not known")
  })

  it("does not claim that an accepted preview happened", () => {
    const accepted = entry({
      state: "accepted",
      verdict_changes: 1,
      pass_to_fail: 1,
    })
    expect(listEffect(accepted)).toEqual({
      title: "Accepted",
      basis: "preview: 1 pass to fail",
    })
  })

  it("says what a rejected change would have done", () => {
    const rejected = entry({
      state: "rejected",
      verdict_changes: 251,
      pass_to_fail: 251,
    })
    expect(listEffect(rejected).basis).toBe("251 passes would have failed")
  })
})

describe("rowMeta", () => {
  const now = Date.parse("2026-12-25T10:25:00Z")

  it("names the file, agent, age and revision", () => {
    expect(rowMeta(entry({ state: "sent_back" }), now)).toBe(
      "graders/default.toml · Claude Code · sent back 25 min ago · revision 1"
    )
  })

  it("leaves a first revision out of a closed row", () => {
    expect(rowMeta(entry({ state: "rejected" }), now)).toBe(
      "graders/default.toml · Claude Code · 25 min ago"
    )
  })
})
