import { describe, expect, it } from "vitest"

import { requestMeta, requestOutcome } from "./requestList"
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
  it("promises delivery only while an agent is connected", () => {
    expect(requestOutcome(request(), "Claude Code")).toEqual({
      basis: "Claude Code gets it with its next call",
    })
    expect(requestOutcome(request(), null)).toEqual({
      basis: "No agent is connected",
    })
  })

  it("says when the agent that has it may be gone", () => {
    const taken = request({ state: "taken", agent: "claude-code 2.1.355" })
    expect(requestOutcome(taken, "Claude Code")).toBeNull()
    expect(requestOutcome(taken, null)).toEqual({
      basis: "Claude Code has it, and no agent is connected now",
    })
  })

  it("gives the agent's reason for a request it closed", () => {
    const declined = request({
      state: "declined",
      agent: "claude-code 2.1.355",
      reason: "tests covers this",
    })
    expect(requestOutcome(declined, null)).toEqual({
      title: "Closed by the agent",
      basis: "“tests covers this”",
    })
  })
})
