import { formatAgo } from "@/components/sift/format"
import type { AgentRequest, ConnectedAgent } from "@/lib/api"
import { agentNames, programName } from "@/lib/data/agentName"
import { recipientOf } from "@/shell/connectedAgents"

export const isOpenRequest = ({ state }: AgentRequest) =>
  state === "asked" || state === "taken"

export function requestMeta(request: AgentRequest, now: number): string {
  if (request.ended_at) return formatAgo(request.ended_at, now)
  return `asked ${formatAgo(request.created_at, now)}`
}

type Agent = Pick<ConnectedAgent, "id" | "client">

/**
 * What came of a request, or keeps it from moving on. Null while an agent works on it.
 * `agents` are those that serve the eval now.
 */
export function requestOutcome(
  request: AgentRequest,
  agents: readonly Agent[]
): { title?: string; basis?: string } | null {
  switch (request.state) {
    case "asked":
      return {
        basis: agents.length
          ? whoIsNext(request, agents)
          : "No agent is connected",
      }
    case "taken": {
      const { program } = agentNames(request.agent ?? "")
      // One from an older sift does not say which session has it.
      if (!request.agent_id) {
        return agents.length
          ? null
          : { basis: `${program} has it, and no agent is connected now` }
      }
      if (agents.some(({ id }) => id === request.agent_id)) return null
      const left = `${program} disconnected before it answered`
      return {
        basis: agents.length ? `${left}. ${whoIsNext(request, agents)}` : left,
      }
    }
    case "declined":
      return { title: "Closed by the agent", basis: `“${request.reason}”` }
    case "withdrawn":
      return { title: "Withdrawn" }
    case "answered":
      return { title: "Answered with a proposal" }
  }
}

/** The open requests, the newest first. */
export const openRequests = (requests: readonly AgentRequest[]) =>
  requests
    .filter(isOpenRequest)
    .sort((a, b) => b.created_at.localeCompare(a.created_at))

/** Where an open request is, in a few words: who has it, or what keeps it waiting. */
export function openRequestStatus(
  request: AgentRequest,
  agents: readonly Agent[]
): string {
  const waiting = requestOutcome(request, agents)?.basis
  return waiting ?? `With ${agentNames(request.agent ?? "").program}`
}

function whoIsNext({ to }: AgentRequest, agents: readonly Agent[]): string {
  const next = recipientOf(agents, to?.id ?? null)
  return next
    ? `${programName(next.client)} gets it with its next call`
    : "The first agent to call sift gets it"
}
