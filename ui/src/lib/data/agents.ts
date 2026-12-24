import type { Summary, TrialListItem } from "../api"
import { groupBy } from "./groupBy"
import { suitePassRate } from "./passRate"

export type Agent = {
  agentId: string
  program: string | null
  version: string | null
  model: string | null
  /** Usually one; the same agent can run under a config and its `name@model` slug. */
  configs: string[]
  /** Every trial it ran, graded or not. */
  trials: number
  passRate: number | null
}

/**
 * Each agent that ran one of the trials, in the order it first appears.
 *
 * A trial carries only its agent's id. The summary is where the server says which program,
 * version and model that is.
 */
export function distinctAgents(
  trials: readonly TrialListItem[],
  summary: Pick<Summary, "configs">
): Agent[] {
  const described = Object.assign(
    {},
    ...Object.values(summary.configs).map((config) => config.agents)
  ) as Summary["configs"][string]["agents"]

  return [...groupBy(trials, (trial) => trial.agent_id)].map(
    ([agentId, own]) => ({
      agentId,
      program: described[agentId]?.program ?? null,
      version: described[agentId]?.version ?? null,
      model: described[agentId]?.model ?? null,
      configs: [...new Set(own.map((trial) => trial.config_slug))].sort(),
      trials: own.length,
      passRate: suitePassRate(own),
    })
  )
}
