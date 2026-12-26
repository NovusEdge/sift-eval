import { useState } from "react"

import { Button } from "@/components/ui/button"
import type { EvalDefinition, Summary, TrialListItem } from "@/lib/api"
import { useFilters } from "@/lib/filters"
import type { ApiState } from "@/lib/useApi"
import { cn } from "@/lib/utils"

import { useCanvasFile } from "./canvas/canvasFile"
import { CheckList } from "./CheckList"
import { checkChain, outcomeBrackets } from "./checkResults"
import { LifecycleCanvas } from "./LifecycleCanvas"
import { TaskList } from "./TaskList"
import { TasksDrawer } from "./TasksDrawer"

/** The eval's checks and tasks: as a list beside a table, or drawn on the canvas. */
export function Lifecycle({
  definition,
  summary,
  trials,
  isCanvas,
}: {
  definition: EvalDefinition
  /** For the current filters. The checks show without it, and only the counts wait. */
  summary: ApiState<Summary>
  /** The trials the filters let through. */
  trials: ApiState<TrialListItem[]>
  isCanvas: boolean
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
  // Here and not in the canvas, so that a trip to the table keeps the document.
  const canvas = useCanvasFile(definition.name)

  const hasCounts = counts?.grader === shownName
  const noChecks = checks.length === 0 && (
    <p className="text-sm text-muted">
      {grader
        ? "This grader has no checks."
        : "The eval names this grader as its default but does not define it."}
    </p>
  )

  return (
    <section
      aria-label={isCanvas ? "Lifecycle" : "Checks & tasks"}
      // The canvas fills the window; the lists are as long as they are, and the screen scrolls.
      className={cn(
        "@container flex flex-col gap-4",
        isCanvas ? "min-h-0 flex-1" : "shrink-0"
      )}
    >
      <header className="flex flex-wrap items-center gap-x-4 gap-y-2 text-sm text-muted">
        {isCanvas && <h2>Lifecycle</h2>}
        {/* A bare name beside a heading read as a lifecycle that could be switched. */}
        <p>
          <span title="The default grader">
            Grader <span className="font-mono text-text">{shownName}</span>
          </span>
          {grader &&
            ` · ${checks.length} ${checks.length === 1 ? "check" : "checks"} in order`}
        </p>
        {otherNames.length > 0 && (
          <p>
            Other graders:{" "}
            <span className="font-mono">{otherNames.join(", ")}</span>
          </p>
        )}
        {isCanvas && (
          <Button
            variant="outline"
            size="sm"
            onClick={openTasks}
            className="ml-auto font-normal"
          >
            Tasks <span className="font-mono text-muted">{tasks.length}</span>
          </Button>
        )}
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
      {isCanvas ? (
        <>
          {noChecks}
          {/* The canvas takes its size from this box, so the box needs one of its own. */}
          <div className="min-h-[440px] flex-1 overflow-clip rounded-xl border border-line">
            <LifecycleCanvas
              // Another eval has other stages, and its own arrangement of them.
              key={definition.name}
              evalName={definition.name}
              canvas={canvas}
              tasks={tasks}
              configs={configs}
              checks={checks}
              trials={trials.data}
              isLoadingTrials={trials.loading}
              isLoadingCounts={loading}
              hasCounts={hasCounts}
              isTasksOpen={areTasksOpen}
              onOpenTasks={openTasks}
            />
          </div>
          <TasksDrawer
            tasks={tasks}
            open={areTasksOpen}
            onOpenChange={setAreTasksOpen}
          />
        </>
      ) : (
        <div className="grid items-start gap-6 @4xl:grid-cols-[400px_1fr]">
          <section
            aria-labelledby="eval-checks"
            className="flex flex-col gap-3"
          >
            <h2 id="eval-checks" className="text-base font-medium">
              Checks
            </h2>
            {noChecks || (
              <CheckList
                checks={checks}
                brackets={grader ? outcomeBrackets(grader) : []}
                isLoading={loading}
                hasCounts={hasCounts}
              />
            )}
          </section>
          <TaskList tasks={tasks} trials={trials.data} />
        </div>
      )}
    </section>
  )
}
