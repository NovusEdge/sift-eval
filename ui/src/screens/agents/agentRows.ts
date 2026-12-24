import type { Summary, TrialListItem } from "@/lib/api"
import { type Agent, distinctAgents } from "@/lib/data/agents"
import { groupByBatch, UNTRACKED } from "@/lib/data/batches"
import { groupBy } from "@/lib/data/groupBy"
import {
  isGraded,
  passRateRange,
  type ShakyTrials,
  shakyTrialIds,
  suitePassRate,
} from "@/lib/data/passRate"
import { trustMark } from "@/lib/data/trust"

import { changeWarning, type RowWarning, warningOver } from "./rowWarning"

export type AgentRow = {
  agent: Agent
  gradedTrials: number
  /** About the agent's pass rate, over every trial shown. */
  warning: RowWarning | null
  /** Null without a graded batch and a graded one before it. */
  lastBatch: LastBatch | null
}

/** The agent's newest graded batch among the trials shown, against the one it ran before. */
export type LastBatch = {
  rate: number
  previousRate: number
  /** About the change between the two rates. */
  warning: RowWarning | null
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
  threshold: number
): AgentRow[] {
  const shownByAgent = groupBy(trials, (trial) => trial.agent_id)
  const baselineByAgent = groupBy(baseline, (trial) => trial.agent_id)

  return distinctAgents(trials, summary)
    .map((agent) => {
      const own = shownByAgent.get(agent.agentId) ?? []
      const ownBaseline = baselineByAgent.get(agent.agentId) ?? []
      return {
        agent,
        gradedTrials: own.filter(isGraded).length,
        warning: rateWarning(own, summary, threshold),
        lastBatch: lastBatchOf(own, ownBaseline, summary),
      }
    })
    .sort((a, b) => compareNames(configNames(a), configNames(b)))
}

const configNames = ({ agent }: AgentRow) => agent.configs.join()

const compareNames = (a: string, b: string) => (a === b ? 0 : a < b ? -1 : 1)

function rateWarning(
  own: readonly TrialListItem[],
  summary: ShakyTrials,
  threshold: number
): RowWarning | null {
  const range = passRateRange(own, shakyTrialIds(summary))
  const mark =
    range && trustMark({ range, trials: own, threshold, comparedWith: null })
  return mark && warningOver(own, summary)
}

function lastBatchOf(
  own: readonly TrialListItem[],
  ownBaseline: readonly TrialListItem[],
  summary: ShakyTrials
): LastBatch | null {
  const last = groupByBatch(own.filter(isGraded)).findLast(isTracked)
  if (!last) return null
  const batches = groupByBatch(ownBaseline).filter(isTracked)
  const position = batches.findIndex(({ id }) => id === last.id)
  const previous = position > 0 ? batches[position - 1] : null
  const rate = suitePassRate(last.trials)
  const previousRate = previous && suitePassRate(previous.trials)
  if (!previous || rate === null || previousRate === null) return null
  return {
    rate,
    previousRate,
    warning: changeWarning(
      last.trials,
      { rate: previousRate, trials: previous.trials },
      summary
    ),
  }
}

const isTracked = ({ id }: { id: string }) => id !== UNTRACKED
