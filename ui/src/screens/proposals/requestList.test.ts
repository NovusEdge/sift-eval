import { describe, expect, it } from "vitest"

import type { AgentRequest } from "@/lib/api"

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

  const outcomeOf = (of: AgentRequest, agents: (typeof claude)[]) =>
    requestOutcome(of, agents, now)
  const takenByClaude = (changes: Partial<AgentRequest> = {}) =>
    request({
      state: "taken",
      agent: "claude-code 2.1.355",
      agent_id: claude.id,
      last_call_at: "2026-12-25T10:24:00Z",
      ...changes,
    })

  it("promises delivery only to an agent that is connected", () => {
    const basisOf = (...of: Parameters<typeof outcomeOf>) =>
      outcomeOf(...of)?.basis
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

  it("says that the agent which gets it is idle, once it has made no call for a while", () => {
    const lastCalledAt = (at: string) => ({
      ...claude,
      started_at: "2026-12-25T09:00:00Z",
      calls: [{ tool: "read_eval", about: {}, at, times: 1, unchanged: 0 }],
    })
    expect(
      outcomeOf(request(), [lastCalledAt("2026-12-25T10:24:00Z")])
    ).toEqual({ basis: "Claude Code gets it with its next call" })
    expect(
      outcomeOf(request(), [lastCalledAt("2026-12-25T10:07:00Z")])
    ).toEqual({
      basis:
        "Claude Code gets it with its next call, and has made none for 18 min",
      idleAgent: "Claude Code",
    })
    // One that connected and has called nothing is idle since it connected.
    const silent = { ...claude, started_at: "2026-12-25T09:25:00Z", calls: [] }
    expect(outcomeOf(request(), [silent])?.basis).toBe(
      "Claude Code gets it with its next call, and has made none for 1 h"
    )
  })

  it("says what sift does about it where the person chose an agent for sift to start", () => {
    const opencode = { program: "opencode", isRunning: false, failure: null }
    const basisOf = (started: typeof opencode | { failure: string }) =>
      requestOutcome(request(), [], now, { ...opencode, ...started })?.basis
    expect(basisOf(opencode)).toBe("sift starts opencode for it")
    expect(basisOf({ ...opencode, isRunning: true })).toBe(
      "sift started opencode for it"
    )
    // sift starts no second turn for it, so the person has to know why the first gave none.
    const failure = "opencode ended with exit code 3: no key for the model"
    expect(basisOf({ failure })).toBe(failure)
    // A connected agent comes first: sift leaves a message to it for a while.
    expect(requestOutcome(request(), [claude], now, opencode)?.basis).toBe(
      "Claude Code gets it with its next call"
    )
  })

  it("says that sift took it back, and promises it to no agent that lost it", () => {
    const takenBack = request({ taken_back_from: [claude] })
    const lost = "Taken back from Claude Code, which kept repeating one call."
    expect(outcomeOf(takenBack, [claude, codex])).toEqual({
      basis: `${lost} Codex gets it with its next call`,
    })
    expect(outcomeOf(takenBack, [claude])).toEqual({
      basis: `${lost} No other agent is connected`,
    })
    expect(outcomeOf(takenBack, [])).toEqual({
      basis: `${lost} No agent is connected`,
    })
  })

  it("says when the agent that had it has gone", () => {
    const taken = takenByClaude()
    expect(outcomeOf(taken, [codex, claude])).toBeNull()
    expect(outcomeOf(taken, [codex])).toEqual({
      basis:
        "Claude Code disconnected before it answered. Codex gets it with its next call",
    })
    expect(outcomeOf(taken, [])).toEqual({
      basis: "Claude Code disconnected before it answered",
    })
  })

  it("says that the agent is stuck while it repeats a call to no effect", () => {
    const stuck = takenByClaude({
      stuck: {
        tool: "read_trial",
        about: { task: "checkout", config_slug: "gpt" },
        times: 230,
        since: "2026-12-25T10:05:00Z",
      },
    })
    expect(outcomeOf(stuck, [claude])).toEqual({
      basis: "Stuck: read trial checkout · gpt 230 times",
      isStuck: true,
    })
    // sift keeps the record after the agent has gone, when nothing repeats any more.
    expect(outcomeOf(stuck, [])?.isStuck).toBeUndefined()
  })

  it("says how long the agent has made no call, from ten minutes on", () => {
    const quiet = takenByClaude({ last_call_at: "2026-12-25T10:13:00Z" })
    expect(outcomeOf(quiet, [claude])).toEqual({ basis: "No call for 12 min" })
    // One that was taken and never called for again counts from when it was given.
    const neverCalled = takenByClaude({
      last_call_at: null,
      delivered_at: "2026-12-25T10:20:00Z",
    })
    expect(outcomeOf(neverCalled, [claude])).toBeNull()
  })

  it("does not know of a request from an older sift whether its agent has gone", () => {
    const taken = request({ state: "taken", agent: "claude-code 2.1.355" })
    expect(outcomeOf(taken, [codex])).toBeNull()
    expect(outcomeOf(taken, [])).toEqual({
      basis: "Claude Code has it, and no agent is connected now",
    })
  })

  it("says in a few words where an open request is", () => {
    expect(openRequestStatus(request(), [], now)).toBe("No agent is connected")
    const taken = takenByClaude()
    expect(openRequestStatus(taken, [claude], now)).toBe("With Claude Code")
    expect(openRequestStatus(taken, [], now)).toBe(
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
    expect(outcomeOf(declined, [])).toEqual({
      title: "Closed by the agent",
      basis: "“tests covers this”",
    })
  })
})
