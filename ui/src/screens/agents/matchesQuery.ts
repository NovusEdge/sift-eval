import type { Agent } from "@/lib/data/agents"

/** Whether any one of the agent's names contains `query`, ignoring case. */
export function matchesQuery(agent: Agent, query: string): boolean {
  const wanted = query.trim().toLowerCase()
  const { program, version, model, configs, agentId } = agent
  return [program, version, model, ...configs, agentId].some((field) =>
    field?.toLowerCase().includes(wanted)
  )
}
