import { useMemo } from "react"

import { Skeleton } from "@/components/fabricui/skeleton"
import { fetchTrials, type Summary, type TrialListItem } from "@/lib/api"
import { startTimeRange } from "@/lib/data/dateRange"
import { useFilters } from "@/lib/filters"
import { useSettings } from "@/lib/settings"
import { combineAnswers, useApi } from "@/lib/useApi"
import { useEvalData } from "@/shell/evalData"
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
      empty={
        data?.[2].length === 0 &&
        (data[1].length === 0
          ? "No trials yet. sift run records them."
          : "No trials match these filters.")
      }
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
  const groups = useMemo(() => {
    const baseline = task
      ? evalTrials.filter((trial) => trial.task === task)
      : evalTrials
    return experimentGroups(
      trials,
      baseline,
      summary,
      regressionThreshold / 100
    )
  }, [trials, evalTrials, summary, task, regressionThreshold])
  return <ExperimentTable groups={groups} />
}
