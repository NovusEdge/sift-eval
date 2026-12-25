import { createContext, useContext } from "react"

import type { ConnectedAgent, EvalEntry } from "@/lib/api"

export type AgentsData = {
  /** Every agent that works through `sift mcp` on a served eval, the last to act first. */
  agents: readonly ConnectedAgent[]
  evals: readonly EvalEntry[]
}

/** Above every screen, the home included. */
export const AgentsContext = createContext<AgentsData>({
  agents: [],
  evals: [],
})

export const useAgentsData = () => useContext(AgentsContext)
