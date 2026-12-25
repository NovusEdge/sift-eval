import { describe, expect, it } from "vitest"

import { headerMeta, reasonParts, threadEntries } from "./page"
import { proposal, revision } from "./testProposal"

const now = Date.parse("2026-12-25T10:10:00Z")

describe("threadEntries", () => {
  const entries = threadEntries(
    proposal({
      revisions: [
        revision({ digest: "a", created_at: "2026-12-25T10:01:00Z" }),
        revision({ digest: "b", created_at: "2026-12-25T10:06:00Z" }),
      ],
      thread: [
        {
          at: "2026-12-25T10:00:00Z",
          author: "person",
          event: "asked",
          text: "They should fail.",
          picks: [],
          delivered_at: "2026-12-25T10:00:00Z",
        },
        {
          at: "2026-12-25T10:02:00Z",
          author: "person",
          event: "sent_back",
          text: "Say why.",
          picks: [{ kind: "check", title: "docs", detail: "", trials: [] }],
          delivered_at: "2026-12-25T10:03:00Z",
        },
        {
          at: "2026-12-25T10:08:00Z",
          author: "person",
          event: "comment",
          text: "More.",
          picks: [],
          delivered_at: null,
        },
      ],
    }),
    now
  )

  it("puts the revisions between the comments by time", () => {
    expect(entries.map((e) => `${e.who} ${e.what}`)).toEqual([
      "You asked for a change · 10 min ago · received by the agent",
      "Claude Code sent revision 1 · 9 min ago",
      "You sent it back · 8 min ago · received by the agent",
      "Claude Code sent revision 2 · 4 min ago",
      "You commented · 2 min ago · the agent gets it with its next call",
    ])
    expect(entries[2].text).toBe("Say why.")
    expect(entries[2].picks.map(({ title }) => title)).toEqual(["docs"])
  })
})

describe("headerMeta", () => {
  it("dates an answered proposal by its answer", () => {
    const accepted = proposal({
      state: "accepted",
      thread: [
        {
          at: "2026-12-25T10:08:00Z",
          author: "person",
          event: "accepted",
          text: "",
          picks: [],
        },
      ],
    })
    expect(headerMeta(accepted, 1, now)).toBe(
      "Claude Code 2.1.355 · revision 1, accepted 2 min ago"
    )
  })

  it("dates an open one by the revision shown", () => {
    expect(headerMeta(proposal(), 1, now)).toBe(
      "Claude Code 2.1.355 · revision 1, sent 10 min ago"
    )
  })
})

describe("reasonParts", () => {
  const trial = {
    task: "import-csv",
    config_slug: "haiku",
    trial_id: "20261224T143440Z-fbaccc",
  }

  it("marks the ids of trials the revision names, and no other", () => {
    const text =
      "Trial 20261224T143440Z-fbaccc, not 20261224T000000Z-aaaaaa, copies."
    expect(reasonParts(text, [trial])).toEqual([
      { text: "Trial " },
      { text: trial.trial_id, trial },
      { text: ", not 20261224T000000Z-aaaaaa, copies." },
    ])
  })
})
