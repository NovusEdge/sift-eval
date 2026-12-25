import { Pager } from "@/components/sift/Pager"
import { usePaged } from "@/components/sift/paging"
import {
  fetchKnownRuns,
  type TaskDefinition,
  type TrialListItem,
} from "@/lib/api"
import { groupBy } from "@/lib/data/groupBy"
import { rateWarning } from "@/lib/data/trust"
import { useFilters } from "@/lib/filters"
import { useSettings } from "@/lib/settings"
import { useApi } from "@/lib/useApi"
import { useEvalData } from "@/shell/evalData"

import { tasksByPassRate } from "./checkResults"
import { waitingText } from "./knownRuns"
import { TaskTable } from "./TaskTable"

/** The eval's tasks with their pass rates under the filters, worst first. */
export function TaskList({
  tasks,
  trials,
}: {
  tasks: TaskDefinition[]
  /** The trials the filters let through, or null until they have loaded. */
  trials: TrialListItem[] | null
}) {
  const { filters } = useFilters()
  const known = useApi(fetchKnownRuns, [], { refetchOnFocus: true })
  const runs = known.data?.runs ?? []
  const waiting = waitingText(runs)
  const knownProblem = known.error?.message ?? known.data?.unreadable.join("; ")
  // The unfiltered summary, as on Overview: no filter changes which trials are stale.
  const { summary } = useEvalData()
  const threshold = useSettings().settings.regressionThreshold / 100
  // Errored trials too: a stale one could be a pass or a fail when graded again.
  const trialsOfTask = groupBy(trials ?? [], (trial) => trial.task)
  const warningFor = (name: string) =>
    summary.data &&
    rateWarning(trialsOfTask.get(name) ?? [], summary.data, {
      threshold,
      comparedWith: null,
    })
  const sorted = tasksByPassRate(tasks, trials ?? [])
  const paged = usePaged(sorted, "evalTasks", JSON.stringify(filters))
  const hidden = tasks.filter((task) => task.has_hidden_tests).length
  const isMixed = hidden > 0 && hidden < tasks.length
  let hiddenText = `${hidden} with hidden tests`
  if (hidden === 0) hiddenText = "no hidden tests"
  else if (hidden === tasks.length) {
    hiddenText =
      tasks.length === 1 ? "with hidden tests" : "all with hidden tests"
  }

  return (
    <section
      aria-labelledby="eval-tasks"
      className="flex min-w-0 flex-col gap-3"
    >
      <header className="flex flex-wrap items-baseline gap-x-3">
        <h2 id="eval-tasks" className="text-base font-medium">
          Tasks
        </h2>
        <span className="text-xs text-muted">
          {tasks.length} {tasks.length === 1 ? "task" : "tasks"}
          {tasks.length > 0 && ` · ${hiddenText}`}
          {waiting && (
            <>
              {" · "}
              <span className="text-undecided">{waiting}</span>
            </>
          )}
        </span>
        {knownProblem && (
          <p role="alert" className="w-full text-xs wrap-anywhere text-muted">
            Known runs left out: {knownProblem}
          </p>
        )}
      </header>
      <div className="overflow-x-auto rounded-xl border border-line bg-surface px-4">
        <TaskTable
          tasks={paged.rows.map(({ task }) => task)}
          rates={{
            of:
              trials &&
              new Map(
                sorted.map(({ task, rate }) => [
                  task.name,
                  { ...rate, warning: warningFor(task.name) },
                ])
              ),
            marksHiddenTests: isMixed,
          }}
          known={{
            of: groupBy(runs, (run) => run.task),
            onConfirmed: () => known.refetch(),
          }}
        />
      </div>
      <Pager paged={paged} />
    </section>
  )
}
