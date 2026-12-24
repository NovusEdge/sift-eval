import { Skeleton } from "@/components/fabricui/skeleton"
import { type EvalDefinition, fetchDefinition, fetchSummary } from "@/lib/api"
import { startTimeRange } from "@/lib/data/dateRange"
import { useFilters } from "@/lib/filters"
import { useApi } from "@/lib/useApi"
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

  return (
    <ScreenFrame
      title="Eval"
      loading={definition.loading && <EvalSkeleton />}
      error={definition.error}
      data={definition.data}
    >
      {definition.data && (
        <div className="flex flex-col gap-6">
          <DefaultGraderChain definition={definition.data} />
          <TaskTable tasks={definition.data.tasks} />
        </div>
      )}
    </ScreenFrame>
  )
}

/** Its own component because the counts can only be asked for once the grader's name is known. */
function DefaultGraderChain({ definition }: { definition: EvalDefinition }) {
  const { experiment, batch, agent, from, to } = useFilters().filters
  const { default_grader: defaultName, graders } = definition
  // The server refuses a grader the eval does not define, and a default can name one.
  const isDefined = graders.some(({ name }) => name === defaultName)
  const filters = {
    experiment,
    batch,
    agent,
    ...startTimeRange(from, to),
    grader: isDefined ? defaultName : undefined,
  }
  // Not combined with the definition: filters change the counts and nothing else here.
  const summary = useApi(() => fetchSummary(filters), [filters], {
    refetchOnFocus: true,
  })
  return <CheckChain definition={definition} summary={summary} />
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
