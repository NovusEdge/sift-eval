import { describe, expect, it } from "vitest"

import { ApiError, type Proposal } from "@/lib/api"

import {
  answerBlock,
  holdsAnswer,
  sentAnswer,
  newerRevision,
  offeredAnswers,
  sendFailure,
} from "./answering"
import { proposal, revision } from "./testProposal"

const state = (changes = {}) => ({
  state: "open" as Proposal["state"],
  outdated: [] as string[],
  notAcceptable: null as string | null,
  newer: null as number | null,
  isSending: false,
  ...changes,
})

describe("answerBlock", () => {
  it("allows every answer to the last revision of an open proposal", () => {
    for (const answer of [
      "accept",
      "send-back",
      "reject",
      "comment",
    ] as const) {
      expect(answerBlock(answer, state())).toBeNull()
    }
  })

  it("refuses a second answer while one is sent", () => {
    expect(answerBlock("comment", state({ isSending: true }))).not.toBeNull()
  })

  it("refuses to accept over a file that changed, and nothing else", () => {
    const outdated = state({ outdated: ["graders/default.toml"] })
    expect(answerBlock("accept", outdated)).toBe(
      "graders/default.toml changed after this was proposed"
    )
    expect(answerBlock("send-back", outdated)).toBeNull()
  })

  it("refuses only the acceptance that the server would refuse", () => {
    const untried = state({ notAcceptable: "Allow a try first." })
    expect(answerBlock("accept", untried)).toBe("Allow a try first.")
    expect(answerBlock("try", untried)).toBeNull()
    expect(answerBlock("send-back", untried)).toBeNull()
  })

  it("lets a sent back proposal be rejected or commented only", () => {
    const sentBack = state({ state: "sent_back" })
    expect(answerBlock("accept", sentBack)).toBe("Waiting for a new revision")
    expect(answerBlock("send-back", sentBack)).not.toBeNull()
    expect(answerBlock("try", sentBack)).not.toBeNull()
    expect(answerBlock("reject", sentBack)).toBeNull()
    expect(answerBlock("comment", sentBack)).toBeNull()
  })

  it("takes only a comment once the proposal is closed", () => {
    const rejected = state({ state: "rejected" })
    expect(answerBlock("reject", rejected)).toBe(
      "This proposal is already rejected"
    )
    expect(answerBlock("comment", rejected)).toBeNull()
  })

  it("answers no revision but the last, though a comment names none", () => {
    const behind = state({ newer: 3 })
    expect(answerBlock("accept", behind)).toBe("Show revision 3 first")
    expect(answerBlock("reject", behind)).not.toBeNull()
    expect(answerBlock("comment", behind)).toBeNull()
  })
})

describe("offeredAnswers", () => {
  // The bar sends the last one on Ctrl+Enter.
  it("ends with one that can be sent for what is written", () => {
    for (const now of ["open", "sent_back", "accepted", "rejected"] as const) {
      const main = offeredAnswers(now, { isEmpty: false }).at(-1)!
      expect(answerBlock(main, state({ state: now })), now).toBeNull()
    }
    expect(offeredAnswers("open", { isEmpty: false }).at(-1)).toBe("send-back")
  })

  it("ends with accepting while nothing is written", () => {
    expect(offeredAnswers("open", { isEmpty: true }).at(-1)).toBe("accept")
  })
})

describe("newerRevision", () => {
  const two = proposal({
    revisions: [revision({ digest: "a" }), revision({ digest: "b" })],
  })

  it("is the number of a revision that came after the one read", () => {
    expect(newerRevision(two, "a")).toBe(2)
    expect(newerRevision(two, "b")).toBeNull()
  })
})

describe("sendFailure", () => {
  const conflict = new ApiError(
    409,
    "The proposal is already rejected",
    "proposal_conflict"
  )

  it("names the revision that made the server refuse", () => {
    const fresh = proposal({
      revisions: [revision({ digest: "a" }), revision({ digest: "b" })],
    })
    expect(sendFailure(conflict, { sentDigest: "a", fresh })).toMatchObject({
      title: "Not sent: Claude Code sent revision 2",
      tone: "warn",
    })
  })

  it("keeps the server's words for any other conflict", () => {
    const fresh = proposal({ revisions: [revision({ digest: "a" })] })
    expect(sendFailure(conflict, { sentDigest: "a", fresh }).text).toBe(
      "The proposal is already rejected"
    )
  })

  it("explains an address that takes no changes", () => {
    const refused = new ApiError(403, "refused", "remote_writes_off")
    expect(sendFailure(refused, { sentDigest: "a" }).text).toContain(
      "--allow-remote-writes"
    )
  })

  it("says the answer was not saved only when the server refused it", () => {
    const title = (error: Error) =>
      sendFailure(error, { sentDigest: "a" }).title
    expect(title(new ApiError(400, "no", "invalid_request"))).toBe(
      "Your answer was not saved"
    )
    for (const lost of [
      new TypeError("Failed to fetch"),
      new ApiError(502, ""),
    ])
      expect(title(lost)).toBe("It is not known whether your answer was saved")
  })
})

describe("holdsAnswer", () => {
  const entry = (event: "comment" | "accepted", text: string) => ({
    at: "2026-12-25T10:00:00Z",
    author: "person" as const,
    agent: null,
    event,
    text,
    picks: [],
    delivered_at: null,
  })
  const before = proposal({ thread: [entry("comment", "Why?")] })

  it("finds the answer only when the thread has one more of it", () => {
    const sent = sentAnswer(before, "comment", " Why? ")
    expect(holdsAnswer(before, sent)).toBe(false)
    const after = proposal({
      thread: [...before.thread, entry("comment", "Why?")],
    })
    expect(holdsAnswer(after, sent)).toBe(true)
    expect(holdsAnswer(after, sentAnswer(before, "accept", "Why?"))).toBe(false)
  })
})
