import { useMemo } from "react"

import { Skeleton } from "@/components/fabricui/skeleton"
import { fetchTrials, type Summary, type TrialListItem } from "@/lib/api"
import { startTimeRange } from "@/lib/data/dateRange"
import { useFilters } from "@/lib/filters"
import { useSettings } from "@/lib/settings"
import { combineAnswers, useApi } from "@/lib/useApi"
import { cn } from "@/lib/utils"
import { useEvalData } from "@/shell/evalData"
import { ScreenFrame } from "@/shell/ScreenFrame"

import { ConsistencyTile, CostTile, PassRateTile } from "./overview/ChartTiles"
import { ConfigTile } from "./overview/ConfigTile"
import { figuresByConfig, seriesStyles } from "./overview/figures"

const LINE_AREA = "col-span-4 col-start-1 row-span-3 row-start-1"
const CONFIG_AREA = "col-span-2"

/**
 * Up to three configs fit beside the line chart, and the lower rows are then short enough
 * for the whole grid to fit a window 900px high. The fourth and fifth config take the places
 * under those three, and any more go below the charts.
 */
function gridLayout(configCount: number) {
  return configCount <= 3
    ? {
        grid: "grid auto-rows-[130px] grid-cols-6 grid-rows-[repeat(3,148px)] gap-4",
        cost: "col-span-3 col-start-1 row-span-2 row-start-4",
        consistency: "col-span-3 col-start-4 row-span-2 row-start-4",
      }
    : {
        grid: "grid auto-rows-[148px] grid-cols-6 gap-4",
        cost: "col-span-2 col-start-1 row-span-2 row-start-4",
        consistency: "col-span-2 col-start-3 row-span-2 row-start-4",
      }
}

export function Overview() {
  // The summary only says which trials are stale or undecided, and no filter changes that.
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
      title="Overview"
      loading={loading && <OverviewSkeleton />}
      error={error}
      data={data}
      empty={
        data &&
        data[2].length === 0 &&
        (data[1].length === 0
          ? "No trials yet. sift run records them."
          : "No trials match these filters.")
      }
    >
      {data && (
        <OverviewTiles
          summary={data[0]}
          evalTrials={data[1]}
          trials={data[2]}
          task={filters.task}
        />
      )}
    </ScreenFrame>
  )
}

function OverviewTiles({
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
  const { currency, regressionThreshold } = useSettings().settings
  const threshold = regressionThreshold / 100

  const figures = useMemo(() => {
    const baseline = task
      ? evalTrials.filter((trial) => trial.task === task)
      : evalTrials
    return figuresByConfig(trials, baseline, summary, threshold)
  }, [trials, evalTrials, summary, task, threshold])

  const series = useMemo(() => {
    const shownConfigs = new Set(trials.map((trial) => trial.config_slug))
    return seriesStyles(evalTrials, shownConfigs)
  }, [trials, evalTrials])

  const lead = series.find(({ color }) => color === "accent")
  const leadFigures = figures.find(({ config }) => config === lead?.config)
  const layout = gridLayout(figures.length)

  return (
    <div className={layout.grid}>
      <PassRateTile
        trials={trials}
        series={series}
        leadPreviousRate={leadFigures?.lastBatch?.previousRate ?? null}
        className={LINE_AREA}
      />
      {figures.map((own) => (
        <ConfigTile
          key={own.config}
          figures={own}
          currency={currency}
          className={cn(CONFIG_AREA, "gap-1 px-6 py-3")}
        />
      ))}
      <CostTile
        trials={trials}
        series={series}
        summary={summary}
        threshold={threshold}
        currency={currency}
        className={layout.cost}
      />
      <ConsistencyTile
        trials={trials}
        series={series}
        className={layout.consistency}
      />
    </div>
  )
}

function OverviewSkeleton() {
  const layout = gridLayout(3)
  const shapes = [
    LINE_AREA,
    CONFIG_AREA,
    CONFIG_AREA,
    CONFIG_AREA,
    layout.cost,
    layout.consistency,
  ]
  return (
    <div className={layout.grid}>
      {shapes.map((area, position) => (
        <Skeleton key={position} shape="block" height="100%" className={area} />
      ))}
    </div>
  )
}
