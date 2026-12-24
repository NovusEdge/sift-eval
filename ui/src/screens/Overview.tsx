import { useState } from "react"

import { Skeleton } from "@/components/fabricui/skeleton"
import { fetchTrials, type Summary, type TrialListItem } from "@/lib/api"
import { startTimeRange } from "@/lib/data/dateRange"
import { noTrialsMessage } from "@/lib/data/noTrialsMessage"
import { useFilters } from "@/lib/filters"
import { combineAnswers, useApi } from "@/lib/useApi"
import { useEvalData } from "@/shell/evalData"
import { ScreenFrame } from "@/shell/ScreenFrame"

import { CostTile, PassRateTile } from "./overview/ChartTiles"
import {
  CUT_ROWS,
  DEFAULT_SORT,
  type OpenedRows,
  type Sort,
} from "./overview/configRows"
import { ConfigTable } from "./overview/ConfigTable"
import { useConfigFigures } from "./overview/useConfigFigures"

const SCREEN = "flex flex-col gap-4"
const LINE_AREA = "h-80 shrink-0"
const LOWER_ROW = "grid h-80 shrink-0 grid-cols-3 gap-4"
const COST_AREA = "col-span-2"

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
  const [sort, setSort] = useState(DEFAULT_SORT)
  const [openedRows, setOpenedRows] = useState(CUT_ROWS)

  return (
    <ScreenFrame
      title="Overview"
      loading={loading && <OverviewSkeleton />}
      error={error}
      data={data}
      empty={data && noTrialsMessage(data[1], data[2])}
    >
      {data && (
        <OverviewTiles
          summary={data[0]}
          evalTrials={data[1]}
          trials={data[2]}
          sort={sort}
          onSort={setSort}
          openedRows={openedRows}
          onOpenedRowsChange={setOpenedRows}
        />
      )}
    </ScreenFrame>
  )
}

function OverviewTiles({
  summary,
  evalTrials,
  trials,
  sort,
  onSort,
  openedRows,
  onOpenedRowsChange,
}: {
  summary: Summary
  /** Every trial of the eval, whatever the filters. */
  evalTrials: TrialListItem[]
  trials: TrialListItem[]
  sort: Sort
  onSort: (sort: Sort) => void
  openedRows: OpenedRows
  onOpenedRowsChange: (opened: OpenedRows) => void
}) {
  const { figures, series, threshold, currency } = useConfigFigures({
    summary,
    evalTrials,
    trials,
  })
  const lead = series.find(({ color }) => color === "accent")
  const leadFigures = figures.find(({ config }) => config === lead?.config)

  return (
    <div className={SCREEN}>
      <PassRateTile
        trials={trials}
        series={series}
        leadLastBatch={leadFigures?.lastBatch ?? null}
        className={LINE_AREA}
      />
      <ConfigTable
        figures={figures}
        trials={trials}
        summary={summary}
        series={series}
        currency={currency}
        sort={sort}
        onSort={onSort}
        openedRows={openedRows}
        onOpenedRowsChange={onOpenedRowsChange}
      />
      <div className={LOWER_ROW}>
        <CostTile
          trials={trials}
          series={series}
          summary={summary}
          threshold={threshold}
          currency={currency}
          className={COST_AREA}
        />
      </div>
    </div>
  )
}

function OverviewSkeleton() {
  return (
    <div className={SCREEN}>
      <Skeleton shape="block" height="100%" className={LINE_AREA} />
      <Skeleton shape="block" height="100%" className="h-96 shrink-0" />
      <div className={LOWER_ROW}>
        <Skeleton shape="block" height="100%" className={COST_AREA} />
      </div>
    </div>
  )
}
