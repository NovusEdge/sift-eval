import type { Summary, TrialListItem } from "@/lib/api"
import { type Agent, distinctAgents } from "@/lib/data/agents"
import { groupByBatch, previousBatch, UNTRACKED } from "@/lib/data/batches"
import { groupBy } from "@/lib/data/groupBy"
import { isGraded, type ShakyTrials, suitePassRate } from "@/lib/data/passRate"
import { finishedTrials } from "@/lib/data/runProgress"
import { changeWarning, rateWarning, type TrustWarning } from "@/lib/data/trust"

export type AgentRow = {
  agent: Agent
  gradedTrials: number
  /** About the agent's pass rate, over every trial shown. */
  rateWarning: TrustWarning | null
  /** Null without a graded batch and a graded one before it. */
  lastBatch: LastBatch | null
}

/** The agent's newest graded batch among the trials shown, against its graded one before. */
export type LastBatch = {
  rate: number
  gradedTrials: number
  rateWarning: TrustWarning | null
  previousRate: number
  changeWarning: TrustWarning | null
}

/**
 * One row per agent, by config, and within a config the agent that ran last first. That
 * order needs `trials` newest first, as the server lists them. `baseline` is where previous
 * batches come from, so it holds batches that a filter keeps out of `trials`.
 */
export function agentRows(
  trials: readonly TrialListItem[],
  baseline: readonly TrialListItem[],
  summary: Pick<Summary, "configs"> & ShakyTrials,
  /** A share: 5 points is 0.05. */
  threshold: number,
  running: ReadonlySet<string> = new Set()
): AgentRow[] {
  const shownByAgent = groupBy(trials, (trial) => trial.agent_id)
  const baselineByAgent = groupBy(
    finishedTrials(baseline, running),
    (trial) => trial.agent_id
  )

  return distinctAgents(trials, summary)
    .map((agent) => {
      const own = shownByAgent.get(agent.agentId) ?? []
      const ownBaseline = baselineByAgent.get(agent.agentId) ?? []
      return {
        agent,
        gradedTrials: own.filter(isGraded).length,
        rateWarning: rateWarning(own, summary, {
          threshold,
          comparedWith: null,
        }),
        lastBatch: lastBatchOf(
          finishedTrials(own, running),
          ownBaseline,
          summary,
          threshold
        ),
      }
    })
    .sort((a, b) => compareNames(configNames(a), configNames(b)))
}

/** The accessible name of the control that opens an agent's row or card. */
export function openLabel(agent: Agent): string {
  const name = [
    agent.program ?? "agent not recorded",
    agent.version,
    agent.configs.join(", "),
    agent.agentId,
  ]
    .filter(Boolean)
    .join(" ")
  return `${name}: open details`
}

/** Opens an agent, given what was pressed, for the dialog to grow from. */
export type OpenAgent = (agent: Agent, origin: Element) => void

const configNames = ({ agent }: AgentRow) => agent.configs.join()

const compareNames = (a: string, b: string) => (a === b ? 0 : a < b ? -1 : 1)

function lastBatchOf(
  own: readonly TrialListItem[],
  ownBaseline: readonly TrialListItem[],
  summary: ShakyTrials,
  threshold: number
): LastBatch | null {
  const last = groupByBatch(own.filter(isGraded)).findLast(
    ({ id }) => id !== UNTRACKED
  )
  const previous = last && previousBatch(groupByBatch(ownBaseline), last.id)
  if (!last || !previous) return null
  const rate = suitePassRate(last.trials)
  const previousRate = suitePassRate(previous.trials)
  if (rate === null || previousRate === null) return null
  return {
    rate,
    gradedTrials: last.trials.length,
    rateWarning: rateWarning(last.trials, summary, {
      threshold,
      comparedWith: previousRate,
    }),
    previousRate,
    changeWarning: changeWarning(
      last.trials,
      { rate: previousRate, trials: previous.trials },
      summary
    ),
  }
}
