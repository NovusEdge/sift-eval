import { useState } from "react"

import { Skeleton } from "@/components/fabricui/skeleton"
import { fetchDefinition, fetchSummary } from "@/lib/api"
import { startTimeRange } from "@/lib/data/dateRange"
import { useFilters } from "@/lib/filters"
import { combineAnswers, useApi } from "@/lib/useApi"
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
  const { experiment, batch, agent, from, to } = useFilters().filters
  const definition = useApi(() => fetchDefinition(evalName), [evalName], {
    refetchOnFocus: true,
  })
  const summary = useApi(
    () =>
      fetchSummary({ experiment, batch, agent, ...startTimeRange(from, to) }),
    [experiment, batch, agent, from, to],
    { refetchOnFocus: true }
  )
  const { data, error, loading } = combineAnswers(definition, summary)
  // Held here because a filter change unmounts the table while the counts load.
  const [openTasks, setOpenTasks] = useState<ReadonlySet<string>>(new Set())

  const toggleTask = (task: string) =>
    setOpenTasks((open) => {
      const next = new Set(open)
      if (!next.delete(task)) next.add(task)
      return next
    })

  return (
    <ScreenFrame
      title="Eval"
      loading={loading && <EvalSkeleton />}
      error={error}
      data={data}
    >
      {data && (
        <div className="flex flex-col gap-6">
          <CheckChain definition={data[0]} summary={data[1]} />
          <TaskTable
            tasks={data[0].tasks}
            openTasks={openTasks}
            onToggle={toggleTask}
          />
        </div>
      )}
    </ScreenFrame>
  )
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
