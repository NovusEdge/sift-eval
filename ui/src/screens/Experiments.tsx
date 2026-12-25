import { useMemo } from "react"

import { Skeleton } from "@/components/fabricui/skeleton"
import { fetchTrials, type Summary, type TrialListItem } from "@/lib/api"
import { startTimeRange } from "@/lib/data/dateRange"
import { noTrialsMessage } from "@/lib/data/noTrialsMessage"
import { finishedTrials } from "@/lib/data/runProgress"
import { useFilters } from "@/lib/filters"
import { useSettings } from "@/lib/settings"
import { combineAnswers, useApi } from "@/lib/useApi"
import { useEvalData } from "@/shell/evalData"
import { useRunningIds } from "@/shell/runs"
import { ScreenFrame } from "@/shell/ScreenFrame"

import { experimentGroups } from "./experiments/experimentGroups"
import { ExperimentTable } from "./experiments/ExperimentTable"

export function Experiments() {
  // The summary only names the shaky trials, and no filter changes which those are.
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
      title="Experiments"
      loading={loading && <Skeleton shape="block" height={320} />}
      error={error}
      data={data}
      empty={data && noTrialsMessage(data[1], data[2])}
    >
      {data && (
        <ExperimentList
          summary={data[0]}
          evalTrials={data[1]}
          trials={data[2]}
          task={filters.task}
        />
      )}
    </ScreenFrame>
  )
}

function ExperimentList({
  summary,
  evalTrials,
  trials,
  task,
}: {
  summary: Summary
  /** Every trial of the eval, whatever the filters. */
  evalTrials: TrialListItem[]
  trials: TrialListItem[]
  /** The task filter, which a previous batch has to follow to be comparable. */
  task: string | undefined
}) {
  const { regressionThreshold } = useSettings().settings
  const running = useRunningIds()
  const groups = useMemo(() => {
    const baseline = task
      ? evalTrials.filter((trial) => trial.task === task)
      : evalTrials
    return experimentGroups(
      trials,
      finishedTrials(baseline, running),
      summary,
      regressionThreshold / 100
    )
  }, [trials, evalTrials, summary, task, regressionThreshold, running])
  return <ExperimentTable groups={groups} />
}
