import { describe, expect, it } from "vitest"

import type { ProposalEntry } from "@/lib/api"

import {
  type BoardCard,
  boardColumns,
  cardMeta,
  cardNote,
  listEffect,
} from "./proposalList"
import { request } from "./testProposal"

const entry = (changes: Partial<ProposalEntry> = {}): ProposalEntry => ({
  id: "p1",
  created_at: "2026-12-25T10:00:00Z",
  updated_at: "2026-12-25T10:00:00Z",
  agent: "claude-code 2.1.355",
  state: "open",
  title: "Fail trials that copy the price rule",
  reason: "why",
  paths: ["graders/default.toml"],
  new_task: null,
  revisions: 1,
  compared: 399,
  verdict_changes: 0,
  pass_to_fail: 0,
  fail_to_pass: 0,
  signs: 0,
  answer_text: null,
  cards: [],
  revised_at: "2026-12-25T10:00:00Z",
  stages: [],
  nothing_done: null,
  reference: null,
  known_broken: 0,
  ...changes,
})

describe("boardColumns", () => {
  const ids = (cards: BoardCard[]) => cards.map(({ id }) => id)

  it("gives each step its column, and an answered request no card", () => {
    const later = "2026-12-25T10:05:00Z"
    const columns = boardColumns(
      [
        entry({ id: "sent back", state: "sent_back" }),
        entry({ id: "open" }),
        entry({ id: "accepted", state: "accepted" }),
      ],
      [
        request({ id: "asked" }),
        request({ id: "taken", state: "taken", delivered_at: later }),
        request({ id: "answered", state: "answered", proposal_id: "open" }),
        request({ id: "declined", state: "declined", ended_at: later }),
      ],
      []
    )
    expect(ids(columns.asked)).toEqual(["asked"])
    expect(ids(columns.withAgent)).toEqual(["taken", "sent back"])
    expect(ids(columns.waiting)).toEqual(["open"])
    expect(ids(columns.closed)).toEqual(["declined", "accepted"])
  })

  it("puts a request back under Asked once the agent that took it has gone", () => {
    const claude = { id: "1-a", client: "claude-code" }
    const taken = request({ state: "taken", agent_id: claude.id })
    expect(ids(boardColumns([], [taken], [claude]).withAgent)).toEqual([
      taken.id,
    ])
    expect(ids(boardColumns([], [taken], []).asked)).toEqual([taken.id])
  })

  it("puts what was closed last first, however old the proposal is", () => {
    const { closed } = boardColumns(
      [
        entry({
          id: "newer",
          state: "rejected",
          updated_at: "2026-12-25T11:00:00Z",
        }),
        entry({
          id: "closed last",
          state: "accepted",
          updated_at: "2026-12-25T12:00:00Z",
        }),
      ],
      [],
      []
    )
    expect(ids(closed)).toEqual(["closed last", "newer"])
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

describe("cardMeta", () => {
  const now = Date.parse("2026-12-25T10:25:00Z")

  it("gives the age and the revision, and leaves a first one out once closed", () => {
    expect(cardMeta(entry({ revisions: 2 }), now)).toBe(
      "25 min ago · revision 2"
    )
    expect(cardMeta(entry({ state: "sent_back" }), now)).toBe(
      "sent back 25 min ago · revision 1"
    )
    expect(cardMeta(entry({ state: "rejected" }), now)).toBe("25 min ago")
  })
})

describe("cardNote", () => {
  it("names who wrote the answer: the agent withdraws, the person does the rest", () => {
    const answer_text = "tests covers this"
    expect(cardNote(entry({ state: "withdrawn", answer_text }))).toBe(
      "Claude Code: “tests covers this”"
    )
    expect(cardNote(entry({ state: "sent_back", answer_text }))).toBe(
      "You: “tests covers this”"
    )
    expect(cardNote(entry({ state: "accepted" }))).toBeUndefined()
  })
})
