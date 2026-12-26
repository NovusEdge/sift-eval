import { Skeleton } from "@/components/fabricui/skeleton"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"
import {
  type EvalDefinition,
  fetchDefinition,
  fetchSummary,
  type Summary,
} from "@/lib/api"
import { startTimeRange } from "@/lib/data/dateRange"
import { useFilters } from "@/lib/filters"
import { navigate } from "@/lib/route"
import { type ApiState, useApi } from "@/lib/useApi"
import { useEvalData } from "@/shell/evalData"
import { ScreenBody, ScreenFrame } from "@/shell/ScreenFrame"

import { BlindSpots } from "./eval/BlindSpots"
import { useUndecided } from "./eval/blindSpots/useUndecidedReport"
import { Lifecycle } from "./eval/Lifecycle"
import { useShownTrials } from "./failures/useShownTrials"

type EvalView = "eval" | "eval-table" | "eval-canvas" | "blind-spots"

export function Eval({ view }: { view: EvalView }) {
  const undecided = useUndecided()
  const isCanvas = view !== "eval-table"
  return (
    <ScreenFrame
      title={view === "blind-spots" ? "Blind spots" : "Eval"}
      actions={view !== "blind-spots" && <ViewToggle isCanvas={isCanvas} />}
    >
      {view === "blind-spots" ? (
        <BlindSpots {...undecided} />
      ) : (
        <LifecycleView isCanvas={isCanvas} />
      )}
    </ScreenFrame>
  )
}

function ViewToggle({ isCanvas }: { isCanvas: boolean }) {
  return (
    <ToggleGroup
      aria-label="View"
      variant="outline"
      size="sm"
      spacing={0}
      value={[isCanvas ? "/eval" : "/eval/table"]}
      // Pressing the current option again gives an empty list.
      onValueChange={([path]) => path && navigate(path)}
    >
      <ToggleGroupItem value="/eval">Canvas</ToggleGroupItem>
      <ToggleGroupItem value="/eval/table">Table</ToggleGroupItem>
    </ToggleGroup>
  )
}

function LifecycleView({ isCanvas }: { isCanvas: boolean }) {
  const { summary } = useEvalData()
  if (summary.data) {
    return <NamedEval evalName={summary.data.suite} isCanvas={isCanvas} />
  }
  return (
    <ScreenBody
      loading={summary.loading && <EvalSkeleton />}
      error={summary.error}
      data={summary.data}
    />
  )
}

function NamedEval({
  evalName,
  isCanvas,
}: {
  evalName: string
  isCanvas: boolean
}) {
  const definition = useApi(() => fetchDefinition(evalName), [evalName], {
    refetchOnFocus: true,
  })
  // Not combined with the definition: filters change the counts and nothing else here.
  const counts = useCounts(definition.data)
  // The run and verdict stages count these.
  const trials = useShownTrials()
  // Counts that never loaded are the canvas's to report, since the rest of the screen is there.
  const failedCountsRefresh = counts.data && counts.error
  // Only with a definition: the frame takes an error without data as the whole screen's.
  const failedTrialsRefresh = definition.data && trials.data && trials.error

  return (
    <ScreenBody
      loading={definition.loading && <EvalSkeleton />}
      error={definition.error ?? failedCountsRefresh ?? failedTrialsRefresh}
      data={definition.data}
    >
      {definition.data && (
        <Lifecycle
          definition={definition.data}
          summary={counts}
          trials={trials}
          isCanvas={isCanvas}
        />
      )}
    </ScreenBody>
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
  return <Skeleton shape="block" height={480} />
}
