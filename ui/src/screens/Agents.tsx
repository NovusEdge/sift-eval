import { useMemo } from "react"

import { Skeleton } from "@/components/fabricui/skeleton"
import { fetchTrials, type Summary, type TrialListItem } from "@/lib/api"
import { startTimeRange } from "@/lib/data/dateRange"
import { type Filters, useFilters } from "@/lib/filters"
import { useSettings } from "@/lib/settings"
import { combineAnswers, useApi } from "@/lib/useApi"
import { useEvalData } from "@/shell/evalData"
import { ScreenFrame } from "@/shell/ScreenFrame"

import { agentRows } from "./agents/agentRows"
import { AgentTable } from "./agents/AgentTable"

export function Agents() {
  // The summary only describes agents and names shaky trials, and no filter changes either.
  const { summary, trials: evalTrials } = useEvalData()
  const { filters } = useFilters()
  const { from, to, ...namedFilters } = filters
  const serverFilters = { ...namedFilters, ...startTimeRange(from, to) }
  const trials = useApi(() => fetchTrials(serverFilters), [serverFilters], {
    refetchOnFocus: true,
  })
  const { data, error, loading } = combineAnswers(summary, evalTrials, trials)

  return (
    <ScreenFrame
      title="Agents"
      loading={loading && <Skeleton shape="block" height={400} />}
      error={error}
      data={data}
      empty={
        data?.[2].length === 0 &&
        (data[1].length === 0
          ? "No trials yet. sift run records them."
          : "No trials match these filters.")
      }
    >
      {data && (
        <AgentList
          summary={data[0]}
          evalTrials={data[1]}
          trials={data[2]}
          filters={filters}
        />
      )}
    </ScreenFrame>
  )
}

function AgentList({
  summary,
  evalTrials,
  trials,
  filters: { task, config },
}: {
  summary: Summary
  /** Every trial of the eval, whatever the filters. */
  evalTrials: TrialListItem[]
  trials: TrialListItem[]
  filters: Filters
}) {
  const { regressionThreshold } = useSettings().settings
  const rows = useMemo(() => {
    // A previous batch is comparable only over the same task and config.
    const baseline = evalTrials.filter(
      (trial) =>
        (!task || trial.task === task) &&
        (!config || trial.config_slug === config)
    )
    return agentRows(trials, baseline, summary, regressionThreshold / 100)
  }, [trials, evalTrials, summary, task, config, regressionThreshold])
  return <AgentTable rows={rows} />
}
