import { ChartNoAxesCombined, Table2 } from "lucide-react"
import { type ReactNode, useMemo, useState } from "react"

import { Skeleton } from "@/components/fabricui/skeleton"
import { SegmentedControl } from "@/components/sift/TimeRangeControl"
import { VerdictMark } from "@/components/sift/VerdictMark"
import { Button } from "@/components/ui/button"
import { fetchSummary, type Summary, type TrialListItem } from "@/lib/api"
import { type CardPlace, useCardLayout, useOverviewView } from "@/lib/cardViews"
import { startTimeRange } from "@/lib/data/dateRange"
import { isFirstRun } from "@/lib/data/newEval"
import { noTrialsMessage } from "@/lib/data/noTrialsMessage"
import { useFilters } from "@/lib/filters"
import { combineAnswers, useApi } from "@/lib/useApi"
import { cn } from "@/lib/utils"
import { useEvalData } from "@/shell/evalData"
import { useRuns } from "@/shell/runs"
import { ScreenFrame } from "@/shell/ScreenFrame"
import { useOverviewBatch } from "@/shell/useOverviewBatch"

import { useShownTrials } from "./failures/useShownTrials"
import { CardGrid } from "./overview/CardGrid"
import { CostTile, PassRateTile } from "./overview/ChartTiles"
import { ChecksCard } from "./overview/ChecksCard"
import { DEFAULT_SORT, type Sort } from "./overview/configRows"
import { ConfigTable } from "./overview/ConfigTable"
import { FirstRun } from "./overview/FirstRun"
import { overviewSentence } from "./overview/sentence"
import { TasksCard } from "./overview/TasksCard"
import { useConfigFigures } from "./overview/useConfigFigures"

const SCREEN = "flex flex-col gap-4"

/** Where the cards start: pass rate and cost on top, tasks and checks under them. */
const DEFAULT_PLACES: CardPlace[] = [
  { id: "pass-rate", x: 0, y: 0, w: 8, h: 8 },
  { id: "cost", x: 8, y: 0, w: 4, h: 8 },
  // High enough for the radars at a readable size, in three rows of three.
  { id: "tasks", x: 0, y: 8, w: 8, h: 19 },
  { id: "checks", x: 8, y: 8, w: 4, h: 8 },
]

const VIEWS = [
  { id: "charts", label: "Charts", icon: ChartNoAxesCombined },
  { id: "table", label: "Table", icon: Table2 },
] as const

/** The figures on show, for what another screen puts under the cards. */
export type ShownFigures = {
  trials: TrialListItem[]
  /** As `trials`, but of every config. */
  ofEveryConfig: TrialListItem[]
  /** Under the filters and the shown batch; null while it loads or after it failed. */
  summary: Summary | null
  summaryError: Error | null
}

export function Overview() {
  return <OverviewScreen title="Overview" />
}

/** Overview, or its cards at the top of a screen that goes on under them. */
export function OverviewScreen({
  title,
  after,
  afterSkeleton,
}: {
  title: string
  after?: (shown: ShownFigures) => ReactNode
  afterSkeleton?: ReactNode
}) {
  // The summary only says which trials are stale or undecided, and no filter changes that.
  const { summary, trials: evalTrials, entry } = useEvalData()
  const { filters } = useFilters()
  const { batch } = useOverviewBatch()
  const { experiment, agent, from, to } = filters
  const trials = useShownTrials({ ofEveryBatch: true })
  // For the checks and findings, which the server counts.
  const summaryFilters = {
    experiment,
    agent,
    batch,
    ...startTimeRange(from, to),
  }
  const shownSummary = useApi(
    () => fetchSummary(summaryFilters),
    [summaryFilters],
    { refetchOnFocus: true }
  )
  const { data, error, loading } = combineAnswers(summary, evalTrials, trials)
  const [sort, setSort] = useState(DEFAULT_SORT)
  const shown = useMemo(() => {
    const ofBatch = (list: TrialListItem[]) =>
      batch ? list.filter((trial) => trial.batch_id === batch) : list
    return trials.data && trials.ofEveryConfig
      ? {
          trials: ofBatch(trials.data),
          ofEveryConfig: ofBatch(trials.ofEveryConfig),
        }
      : null
  }, [trials.data, trials.ofEveryConfig, batch])

  // No filter could change what an eval with no trials at all shows.
  if (entry && isFirstRun(evalTrials.data)) {
    return (
      <ScreenFrame title={title} showFilters={false}>
        <FirstRun entry={entry} />
      </ScreenFrame>
    )
  }

  return (
    <ScreenFrame
      title={title}
      loading={
        loading && (
          <div className={SCREEN}>
            <OverviewSkeleton />
            {afterSkeleton}
          </div>
        )
      }
      error={error ?? shownSummary.error}
      data={data}
      empty={data && shown && noTrialsMessage(data[1], shown.trials)}
    >
      {data && shown && (
        // `shrink-0`: the screen is a flex column that scrolls.
        <div className={cn(SCREEN, "shrink-0")}>
          <OverviewContent
            summary={data[0]}
            shownSummary={shownSummary.data}
            evalTrials={data[1]}
            trials={shown.trials}
            sort={sort}
            onSort={setSort}
          />
          {after?.({
            ...shown,
            summary: shownSummary.data,
            summaryError: shownSummary.error,
          })}
        </div>
      )}
    </ScreenFrame>
  )
}

function OverviewContent({
  summary,
  shownSummary,
  evalTrials,
  trials,
  sort,
  onSort,
}: {
  summary: Summary
  /** Under the filters and the shown batch; null while it loads. */
  shownSummary: Summary | null
  /** Every trial of the eval, whatever the filters. */
  evalTrials: TrialListItem[]
  trials: TrialListItem[]
  sort: Sort
  onSort: (sort: Sort) => void
}) {
  const { figures, series, threshold } = useConfigFigures({
    summary,
    evalTrials,
    trials,
  })
  const [view, setView] = useOverviewView(summary.suite)
  const [places, setPlaces] = useCardLayout(summary.suite, DEFAULT_PLACES)
  const isArranged = JSON.stringify(places) !== JSON.stringify(DEFAULT_PLACES)

  const cards = [
    {
      id: "pass-rate",
      min: { w: 5, h: 6 },
      content: <PassRateTile trials={trials} series={series} />,
    },
    {
      id: "cost",
      min: { w: 3, h: 6 },
      content: (
        <CostTile
          trials={trials}
          series={series}
          figures={figures}
          summary={summary}
          threshold={threshold}
        />
      ),
    },
    {
      id: "tasks",
      min: { w: 5, h: 6 },
      content: (
        <TasksCard
          trials={trials}
          summary={summary}
          shownSummary={shownSummary}
          figures={figures}
          series={series}
        />
      ),
    },
    {
      id: "checks",
      min: { w: 3, h: 5 },
      content: <ChecksCard summary={shownSummary} />,
    },
  ]

  return (
    <div className={SCREEN}>
      <div className="flex flex-wrap items-center justify-between gap-4">
        <Sentence trials={trials} />
        <div className="ml-auto flex items-center gap-2">
          {view === "charts" && isArranged && (
            <Button variant="ghost" size="sm" onClick={() => setPlaces(null)}>
              Reset layout
            </Button>
          )}
          <SegmentedControl
            size="sm"
            name="Show as"
            items={VIEWS}
            value={view}
            onChange={setView}
          />
        </div>
      </div>
      {view === "table" ? (
        <ConfigTable
          figures={figures}
          trials={trials}
          summary={summary}
          series={series}
          sort={sort}
          onSort={onSort}
        />
      ) : (
        <CardGrid cards={cards} places={places} onPlacesChange={setPlaces} />
      )}
    </div>
  )
}

function Sentence({ trials }: { trials: TrialListItem[] }) {
  const { lead, cutName, outcomes } = overviewSentence(
    trials,
    useRuns().batches
  )
  return (
    <p className="text-base" title={cutName}>
      {lead}
      {outcomes.map(({ verdict, text }) => (
        <span key={verdict}>
          ,{" "}
          <span aria-hidden className="mr-1 inline-flex align-baseline">
            <VerdictMark verdict={verdict} size={10} />
          </span>
          {text}
        </span>
      ))}
      .
    </p>
  )
}

function OverviewSkeleton() {
  return (
    <div className={SCREEN}>
      <Skeleton shape="block" height="100%" className="h-108 shrink-0" />
      <Skeleton shape="block" height="100%" className="h-248 shrink-0" />
    </div>
  )
}
