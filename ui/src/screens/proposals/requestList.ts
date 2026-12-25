import { formatAgo } from "@/components/sift/format"
import type { AgentRequest } from "@/lib/api"
import { agentNames } from "@/lib/data/agentName"

export const isOpenRequest = ({ state }: AgentRequest) =>
  state === "asked" || state === "taken"

export function requestMeta(request: AgentRequest, now: number): string {
  if (request.ended_at) return formatAgo(request.ended_at, now)
  return `asked ${formatAgo(request.created_at, now)}`
}

/**
 * What came of a request, or keeps it from moving on. Null while an agent works on it.
 * `connected` names an agent that serves the eval now, if there is one.
 */
export function requestOutcome(
  request: AgentRequest,
  connected: string | null
): { title?: string; basis?: string } | null {
  switch (request.state) {
    case "asked":
      return {
        basis: connected
          ? `${connected} gets it with its next call`
          : "No agent is connected",
      }
    case "taken": {
      if (connected) return null
      const { program } = agentNames(request.agent ?? "")
      return { basis: `${program} has it, and no agent is connected now` }
    }
    case "declined":
      return { title: "Closed by the agent", basis: `“${request.reason}”` }
    case "withdrawn":
      return { title: "Withdrawn" }
    case "answered":
      return { title: "Answered with a proposal" }
  }
}
