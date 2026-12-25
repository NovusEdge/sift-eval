import { describe, expect, it } from "vitest"

import type { Proposal } from "@/lib/api"

import {
  awaitsAgent,
  headerMeta,
  openComments,
  reasonParts,
  threadEntries,
} from "./page"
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
    expect(entries.map((e) => `${e.agent ?? "You"} ${e.what}`)).toEqual([
      "You asked for a change · 10 min ago",
      "claude-code 2.1.355 sent revision 1 · 9 min ago",
      "You sent it back · 8 min ago",
      "claude-code 2.1.355 sent revision 2 · 4 min ago",
      "You commented · 2 min ago · the agent gets it with its next call",
    ])
    expect(entries[2].text).toBe("Say why.")
    expect(entries[2].picks.map(({ title }) => title)).toEqual(["docs"])
  })

  it("numbers what can be resolved by its place in the thread, not on the page", () => {
    expect(entries.map((e) => e.comment?.number)).toEqual([
      undefined,
      undefined,
      2,
      undefined,
      3,
    ])
  })
})

const said = (
  changes: Partial<Proposal["thread"][number]> = {}
): Proposal["thread"][number] => ({
  at: "2026-12-25T10:02:00Z",
  author: "person",
  event: "comment",
  text: "Does it also find the price rule?",
  picks: [],
  delivered_at: "2026-12-25T10:03:00Z",
  ...changes,
})

const byPerson = {
  at: "2026-12-25T10:09:00Z",
  agent: null,
  revision: null,
  note: "",
}

describe("a comment's resolution", () => {
  const shown = (entry: Proposal["thread"][number]) => {
    const all = threadEntries(proposal({ thread: [entry] }), now)
    return all.find(({ comment }) => comment)!
  }

  it("says who resolved it and in which revision", () => {
    const agent = "codex-mcp-client 0.98.0"
    const inRevision = { ...byPerson, agent, revision: 2, note: "Line 23." }
    expect(shown(said({ resolved: inRevision })).comment?.resolution).toEqual({
      agent,
      what: "resolved it in revision 2",
      note: "Line 23.",
    })
    expect(
      shown(said({ resolved: { ...inRevision, revision: null } })).comment
        ?.resolution?.what
    ).toBe("resolved it · 1 min ago")
    expect(shown(said({ resolved: byPerson })).comment?.resolution).toEqual({
      agent: null,
      what: "resolved it · 1 min ago",
      note: "",
    })
  })

  it("promises delivery only of a comment that is open", () => {
    const unread = { delivered_at: null }
    expect(shown(said({ ...unread, resolved: byPerson })).what).toBe(
      "commented · 8 min ago"
    )
    const reopened_at = "2026-12-25T10:09:30Z"
    expect(shown(said({ ...unread, reopened_at })).what).toBe(
      "commented · 8 min ago · you reopened it · the agent gets it with its next call"
    )
    expect(shown(said({ reopened_at })).what).toBe(
      "commented · 8 min ago · you reopened it"
    )
  })
})

describe("a comment that an agent was given", () => {
  const claude = { id: "1-a", client: "claude-code" }
  const given = said({ delivered_to: claude, agents_said_before: 1 })
  const shown = (
    agents: Parameters<typeof threadEntries>[2],
    thread = [given]
  ) =>
    threadEntries(proposal({ thread }), now, agents).find(
      ({ comment }) => comment
    )!
  const withLastCall = (at: string, unchanged = 0) => ({
    ...claude,
    calls: [{ tool: "read_proposal", about: {}, at, times: 1, unchanged }],
  })

  it("says which agent has it, and how long that agent has made no call", () => {
    expect(shown([withLastCall("2026-12-25T10:09:00Z")]).what).toBe(
      "commented · 8 min ago · with Claude Code"
    )
    expect(shown([withLastCall("2026-12-25T09:58:00Z")]).what).toBe(
      "commented · 8 min ago · no call for 12 min"
    )
  })

  it("says that the agent is stuck from the fifth result that is the same", () => {
    const at = "2026-12-25T10:09:00Z"
    expect(shown([withLastCall(at, 3)]).stuck).toBeNull()
    expect(shown([withLastCall(at, 4)])).toMatchObject({
      what: "commented · 8 min ago",
      stuck: "Stuck: read a proposal 5 times",
    })
  })

  it("promises it to the next agent once the one that had it has gone", () => {
    const left =
      "commented · 8 min ago · Claude Code disconnected before it answered"
    expect(shown([]).what).toBe(left)
    const codex = { id: "2-b", client: "codex-mcp-client", calls: [] }
    expect(shown([codex]).what).toBe(
      `${left} · the agent gets it with its next call`
    )
  })

  it("says nothing of one that an agent wrote after", () => {
    const reply = said({ author: "agent", text: "Yes, line 23." })
    expect(shown([], [given, reply]).what).toBe("commented · 8 min ago")
  })
})

describe("openComments", () => {
  it("leaves out the resolved, the agent's and answers without words", () => {
    const pick = {
      kind: "check" as const,
      title: "docs",
      detail: "",
      trials: [],
    }
    const thread = [
      said({ text: "Open." }),
      said({ text: "Done.", resolved: byPerson }),
      said({ text: "A reply.", author: "agent" }),
      said({ text: "", event: "try_allowed" }),
      said({ text: "", picks: [pick] }),
      said({ text: "No.", event: "sent_back" }),
    ]
    expect(openComments({ thread })).toEqual(["Open.", "docs", "No."])
  })
})

describe("awaitsAgent", () => {
  it("does not wait on a comment resolved before an agent read it", () => {
    const unread = { delivered_at: null }
    expect(awaitsAgent(said(unread))).toBe(true)
    expect(awaitsAgent(said())).toBe(false)
    expect(awaitsAgent(said({ ...unread, resolved: byPerson }))).toBe(false)
    // The agent still has to hear that the proposal was sent back.
    expect(
      awaitsAgent(said({ ...unread, event: "sent_back", resolved: byPerson }))
    ).toBe(true)
    // It has heard of that once the comment could be reopened.
    const reopened_at = "2026-12-25T10:09:30Z"
    expect(
      awaitsAgent(
        said({
          ...unread,
          event: "sent_back",
          resolved: byPerson,
          reopened_at,
        })
      )
    ).toBe(false)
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

  it("marks what an agent put between backticks, and links an id it put there", () => {
    const text =
      "`discount` fails `docs` in `20261224T143440Z-fbaccc`. A lone ` stays."
    expect(reasonParts(text, [trial])).toEqual([
      { text: "discount", isCode: true },
      { text: " fails " },
      { text: "docs", isCode: true },
      { text: " in " },
      { text: trial.trial_id, trial },
      { text: ". A lone ` stays." },
    ])
  })
})
