import { useState } from "react"

import { Button } from "@/components/ui/button"
import type { EvalDefinition, Summary, TrialListItem } from "@/lib/api"
import { useFilters } from "@/lib/filters"
import type { ApiState } from "@/lib/useApi"

import { checkChain } from "./checkResults"
import { LifecycleCanvas } from "./LifecycleCanvas"
import { TasksDrawer } from "./TasksDrawer"

export function Lifecycle({
  definition,
  summary,
  trials,
  toDecide,
}: {
  definition: EvalDefinition
  /** For the current filters. The canvas shows without it, and only the counts wait. */
  summary: ApiState<Summary>
  /** The trials the filters let through. */
  trials: ApiState<TrialListItem[]>
  /** Behaviours without a decision under the filters, or null until known. */
  toDecide: number | null
}) {
  const { data: counts, error, loading } = summary
  const loadError = (!counts && error) || (!trials.data && trials.error)
  const { filters } = useFilters()
  const { graders, default_grader: shownName, tasks, configs } = definition
  const grader = graders.find(({ name }) => name === shownName)
  const otherNames = graders
    .map(({ name }) => name)
    .filter((name) => name !== shownName)
  const checks = grader ? checkChain(grader, counts, filters) : []

  const [areTasksOpen, setAreTasksOpen] = useState(false)
  const openTasks = () => setAreTasksOpen(true)

  return (
    <section
      aria-labelledby="eval-lifecycle"
      className="flex min-h-0 flex-1 flex-col gap-4"
    >
      <header className="flex flex-wrap items-center gap-x-4 gap-y-2 text-sm text-muted">
        <h2 id="eval-lifecycle">Lifecycle</h2>
        {/* A bare name beside the heading read as a lifecycle that could be switched. */}
        <span title="The default grader">
          grader <span className="font-mono text-text">{shownName}</span>
        </span>
        {otherNames.length > 0 && (
          <p>
            Other graders:{" "}
            <span className="font-mono">{otherNames.join(", ")}</span>
          </p>
        )}
        <Button
          variant="outline"
          size="sm"
          onClick={openTasks}
          className="ml-auto font-normal"
        >
          Tasks <span className="font-mono text-muted">{tasks.length}</span>
        </Button>
      </header>
      {/* For reloads, such as after a filter change. On the first load the element arrives with
          its text, which screen readers may not announce. */}
      <p role="status" className="sr-only">
        {loading && "Loading counts"}
      </p>
      {loadError && (
        <p role="alert" className="text-sm">
          Could not load the counts:{" "}
          <span className="font-mono text-muted">{loadError.message}</span>
        </p>
      )}
      {grader && counts && counts.grader !== shownName && (
        <p className="text-sm text-muted">
          The server is showing grades from{" "}
          <span className="font-mono">{counts.grader}</span>, so the checks have
          no counts.
        </p>
      )}
      {checks.length === 0 && (
        <p className="text-sm text-muted">
          {grader
            ? "This grader has no checks."
            : "The eval names this grader as its default but does not define it."}
        </p>
      )}
      {/* The canvas takes its size from this box, so the box needs one of its own. */}
      <div className="min-h-[440px] flex-1 rounded-sm border border-line">
        <LifecycleCanvas
          // Another eval has other stages, and its own arrangement of them.
          key={definition.name}
          evalName={definition.name}
          tasks={tasks}
          configs={configs}
          checks={checks}
          trials={trials.data}
          isLoadingTrials={trials.loading}
          isLoadingCounts={loading}
          hasCounts={counts?.grader === shownName}
          toDecide={toDecide}
          onOpenTasks={openTasks}
        />
      </div>
      <TasksDrawer
        tasks={tasks}
        open={areTasksOpen}
        onOpenChange={setAreTasksOpen}
      />
    </section>
  )
}
