import { describe, expect, it } from "vitest"

import {
  openRequests,
  openRequestStatus,
  requestMeta,
  requestOutcome,
} from "./requestList"
import { request } from "./testProposal"

const now = Date.parse("2026-12-25T10:25:00Z")

describe("requestMeta", () => {
  it("dates an open request by when it was asked, and a closed one by its end", () => {
    expect(requestMeta(request(), now)).toBe("asked 25 min ago")
    const declined = request({
      state: "declined",
      ended_at: "2026-12-25T10:20:00Z",
    })
    expect(requestMeta(declined, now)).toBe("5 min ago")
  })
})

describe("requestOutcome", () => {
  const claude = { id: "1-a", client: "claude-code" }
  const codex = { id: "2-b", client: "codex-mcp-client" }

  it("promises delivery only to an agent that is connected", () => {
    const basisOf = (...of: Parameters<typeof requestOutcome>) =>
      requestOutcome(...of)?.basis
    expect(basisOf(request(), [])).toBe("No agent is connected")
    expect(basisOf(request(), [claude])).toBe(
      "Claude Code gets it with its next call"
    )
    expect(basisOf(request(), [claude, codex])).toBe(
      "The first agent to call sift gets it"
    )
    const toCodex = request({ to: codex })
    expect(basisOf(toCodex, [claude, codex])).toBe(
      "Codex gets it with its next call"
    )
    expect(basisOf(toCodex, [claude])).toBe(
      "Claude Code gets it with its next call"
    )
  })

  it("says when the agent that had it has gone", () => {
    const taken = request({
      state: "taken",
      agent: "claude-code 2.1.355",
      agent_id: claude.id,
    })
    expect(requestOutcome(taken, [codex, claude])).toBeNull()
    expect(requestOutcome(taken, [codex])).toEqual({
      basis:
        "Claude Code disconnected before it answered. Codex gets it with its next call",
    })
    expect(requestOutcome(taken, [])).toEqual({
      basis: "Claude Code disconnected before it answered",
    })
  })

  it("does not know of a request from an older sift whether its agent has gone", () => {
    const taken = request({ state: "taken", agent: "claude-code 2.1.355" })
    expect(requestOutcome(taken, [codex])).toBeNull()
    expect(requestOutcome(taken, [])).toEqual({
      basis: "Claude Code has it, and no agent is connected now",
    })
  })

  it("says in a few words where an open request is", () => {
    expect(openRequestStatus(request(), [])).toBe("No agent is connected")
    const taken = request({
      state: "taken",
      agent: "claude-code 2.1.355",
      agent_id: claude.id,
    })
    expect(openRequestStatus(taken, [claude])).toBe("With Claude Code")
    expect(openRequestStatus(taken, [])).toBe(
      "Claude Code disconnected before it answered"
    )
  })

  it("lists the open requests with the newest first", () => {
    const older = request({ id: "a", created_at: "2026-12-25T09:00:00Z" })
    const newer = request({ id: "b", created_at: "2026-12-25T10:00:00Z" })
    const closed = request({ id: "c", state: "withdrawn" })
    expect(openRequests([older, closed, newer]).map(({ id }) => id)).toEqual([
      "b",
      "a",
    ])
  })

  it("gives the agent's reason for a request it closed", () => {
    const declined = request({
      state: "declined",
      agent: "claude-code 2.1.355",
      reason: "tests covers this",
    })
    expect(requestOutcome(declined, [])).toEqual({
      title: "Closed by the agent",
      basis: "“tests covers this”",
    })
  })
})
