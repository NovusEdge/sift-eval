import { Skeleton } from "@/components/fabricui/skeleton"
import {
  type EvalDefinition,
  fetchDefinition,
  fetchSummary,
  type Summary,
} from "@/lib/api"
import { startTimeRange } from "@/lib/data/dateRange"
import { useFilters } from "@/lib/filters"
import { type ApiState, useApi } from "@/lib/useApi"
import { useEvalData } from "@/shell/evalData"
import { ScreenFrame } from "@/shell/ScreenFrame"

import { CheckChain } from "./eval/CheckChain"
import { TaskTable } from "./eval/TaskTable"

export function Eval() {
  const { summary } = useEvalData()
  if (summary.data) return <NamedEval evalName={summary.data.suite} />
  return (
    <ScreenFrame
      title="Eval"
      loading={summary.loading && <EvalSkeleton />}
      error={summary.error}
      data={summary.data}
    />
  )
}

function NamedEval({ evalName }: { evalName: string }) {
  const definition = useApi(() => fetchDefinition(evalName), [evalName], {
    refetchOnFocus: true,
  })
  // Not combined with the definition: filters change the counts and nothing else here.
  const counts = useCounts(definition.data)
  // Counts that never loaded are the chain's to report, since the rest of the screen is there.
  const failedCountsRefresh = counts.data && counts.error

  return (
    <ScreenFrame
      title="Eval"
      loading={definition.loading && <EvalSkeleton />}
      error={definition.error ?? failedCountsRefresh}
      data={definition.data}
    >
      {definition.data && (
        <div className="flex flex-col gap-6">
          <CheckChain definition={definition.data} summary={counts} />
          <TaskTable tasks={definition.data.tasks} />
        </div>
      )}
    </ScreenFrame>
  )
}

/** For the default grader and the current filters. No data until the definition names one. */
function useCounts(definition: EvalDefinition | null): ApiState<Summary> {
  const { experiment, batch, agent, from, to } = useFilters().filters
  const grader = definition && definedDefaultGrader(definition)
  const filters = { experiment, batch, agent, ...startTimeRange(from, to) }
  return useApi(
    async () => (grader ? fetchSummary({ ...filters, grader }) : null),
    [filters, grader],
    { refetchOnFocus: true }
  )
}

/** An eval can name a default it does not define, and the server refuses such a grader. */
function definedDefaultGrader({ default_grader, graders }: EvalDefinition) {
  return graders.find(({ name }) => name === default_grader)?.name ?? null
}

function EvalSkeleton() {
  return (
    <div className="flex flex-col gap-6">
      <div className="grid grid-cols-[repeat(auto-fill,minmax(13rem,1fr))] gap-x-10 gap-y-4">
        {Array.from({ length: 4 }, (_, index) => (
          <Skeleton key={index} shape="block" height={264} />
        ))}
      </div>
      <Skeleton shape="block" height={480} />
    </div>
  )
}
