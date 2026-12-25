import { createContext, useContext } from "react"

import type { ConnectedAgent, EvalEntry } from "@/lib/api"
import { servesEval } from "@/lib/data/agentCalls"
import { evalIn, usePathname } from "@/lib/route"

export type AgentsData = {
  /** Every agent that works through `sift mcp` on a served eval, the last to act first. */
  agents: readonly ConnectedAgent[]
  evals: readonly EvalEntry[]
  /** False until the server has answered for both, when an empty list says nothing yet. */
  isKnown: boolean
}

/** Above every screen, the home included. */
export const AgentsContext = createContext<AgentsData>({
  agents: [],
  evals: [],
  isKnown: true,
})

export const useAgentsData = () => useContext(AgentsContext)

const MOST_FACES = 3

/** Which agents a small stack draws, and how many are only counted. */
export function facesOf<Agent>(agents: readonly Agent[]) {
  const shown = agents.length > MOST_FACES ? MOST_FACES - 1 : agents.length
  return { faces: agents.slice(0, shown), more: agents.length - shown }
}

/**
 * Who gets a message: the agent the person chose, else the usual one, else the only one there
 * is. Null when it goes to whoever calls sift first, as it does once the chosen one has gone.
 */
export function recipientOf<Agent extends { id: string }>(
  agents: readonly Agent[],
  chosen: string | null,
  usual: string | null = null
): Agent | null {
  const withId = (id: string | null) => agents.find((agent) => agent.id === id)
  return (
    withId(chosen) ?? withId(usual) ?? (agents.length === 1 ? agents[0] : null)
  )
}

/**
 * The eval on the screen and the agents that serve it. `name` is null on the home. While
 * `areAgentsKnown` is false, no agents does not mean that the one that had something has gone.
 */
export function useOpenEval(): {
  name: string | null
  entry: EvalEntry | undefined
  agents: readonly ConnectedAgent[]
  areAgentsKnown: boolean
} {
  const { agents, evals, isKnown } = useAgentsData()
  const name = evalIn(usePathname())
  const entry = evals.find((listed) => listed.name === name)
  return {
    name,
    entry,
    areAgentsKnown: isKnown,
    agents: entry
      ? agents.filter(({ paths }) => servesEval(paths, entry.path))
      : [],
  }
}
