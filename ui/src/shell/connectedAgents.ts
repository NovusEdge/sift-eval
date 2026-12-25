import { createContext, useContext } from "react"

import type { ConnectedAgent, EvalEntry } from "@/lib/api"
import { servesEval } from "@/lib/data/agentCalls"
import { evalIn, usePathname } from "@/lib/route"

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

/** The eval on the screen and the agents that serve it. `name` is null on the home. */
export function useOpenEval(): {
  name: string | null
  entry: EvalEntry | undefined
  agents: readonly ConnectedAgent[]
} {
  const { agents, evals } = useAgentsData()
  const name = evalIn(usePathname())
  const entry = evals.find((listed) => listed.name === name)
  return {
    name,
    entry,
    agents: entry
      ? agents.filter(({ paths }) => servesEval(paths, entry.path))
      : [],
  }
}
