import type { ReactNode } from "react"

import {
  BY_CHECK_NOTE,
  CheckBars,
  failedOf,
} from "@/components/sift/charts/CheckBars"
import {
  averageCostIn,
  type Measure,
  PASS_RATE,
} from "@/components/sift/charts/measure"
import type { ChartSeries } from "@/components/sift/charts/PassRateLine"
import { radarChoice } from "@/components/sift/charts/radarData"
import { RadarView } from "@/components/sift/charts/RadarView"
import { ScatterDots } from "@/components/sift/charts/ScatterDots"
import { NothingToDraw } from "@/components/sift/NothingToDraw"
import type { Summary, TrialListItem } from "@/lib/api"
import { UNTRACKED } from "@/lib/data/batches"
import { checkCounts } from "@/lib/data/checkCounts"
import type { Currency } from "@/lib/data/cost"
import type { Filters } from "@/lib/filters"
import { navigate, trialPath } from "@/lib/route"
import type { ConfigFigures } from "@/screens/overview/figures"

import { ChartLanes } from "./ChartLanes"
import {
  groupTrials,
  hasValues,
  measureDots,
  measureSeries,
  measureValue,
  type TrialGroup,
  trialGrid,
} from "./chartData"
import {
  type ChartDefinition,
  chartTitle,
  GROUPING_PLURALS,
  MEASURE_NAMES,
  type MeasureId,
  type TrialGrouping,
} from "./chartDefinition"
import { GroupBars, OutcomeSplits, RangeDots, ValueBars } from "./GroupCharts"
import { MarksGrid } from "./MarksGrid"
import { TrialStrip } from "./TrialStrip"

/** What every tile draws from. */
export type DashboardData = {
  /** The trials the filters select. */
  trials: TrialListItem[]
  /** Over the whole eval; says which trials are stale or undecided. */
  summary: Summary
  /** Over the filters the summary endpoint has: all but config and task. */
  filteredSummary: Summary
  filters: Filters
  /** Every config the eval has trials of, whatever the filters. */
  configs: string[]
  /** The configs among the trials, with their styles. */
  series: ChartSeries[]
  figures: ConfigFigures[]
  /** What to call each agent, by id. */
  agentNames: ReadonlyMap<string, string>
  currency: Currency
  /** A share: 5 points is 0.05. */
  threshold: number
}

const count = (value: number) =>
  value.toLocaleString("en-US", { maximumFractionDigits: 1 })

export function measureIn(measure: MeasureId, currency: Currency): Measure {
  if (measure === "pass-rate") return PASS_RATE
  if (measure === "average-cost") return averageCostIn(currency)
  return { name: MEASURE_NAMES[measure], format: count }
}

/** Draws a chart from the builder. The line chart's dialog is `LineChartDialog` instead. */
export function ChartView({
  chart,
  trials,
  data,
  isExpanded = false,
  rangeFilter = {},
  onShowAll,
}: {
  chart: ChartDefinition
  /** Those of `data` in the time range that is shown. */
  trials: TrialListItem[]
  data: DashboardData
  isExpanded?: boolean
  /** Added to a link to the trials, for a dialog's time range. */
  rangeFilter?: Filters
  /** For a line chart, which shows only the lanes that fit. */
  onShowAll?: () => void
}) {
  const { type, measure: measureId, grouping, secondMeasure } = chart
  const { series, currency, agentNames, summary, threshold } = data
  const measure = measureIn(measureId, currency)
  const name = chartTitle(chart)

  if (grouping === "check") {
    return <CheckChart {...{ chart, data, isExpanded }} />
  }
  if (type === "line") {
    const points = measureSeries(trials, measureId)
    if (!hasValues(points)) {
      return <NothingToDraw>{NO_VALUE[measureId]}</NothingToDraw>
    }
    return (
      <ChartLanes {...{ name, points, measure, trials, data, onShowAll }} />
    )
  }

  const openTrial = ({ task, config_slug, trial_id }: TrialListItem) =>
    navigate(trialPath(task, config_slug, trial_id))
  if (type === "grid") {
    return (
      <MarksGrid
        grid={trialGrid(
          trials,
          grouping,
          chart.secondGrouping as TrialGrouping,
          agentNames
        )}
        measure={measureId}
        currency={currency}
        onTrialOpen={openTrial}
      />
    )
  }

  const groups = groupTrials(trials, grouping, agentNames)
  const colorOf = ({ key }: TrialGroup) =>
    (grouping === "config" &&
      series.find(({ config }) => config === key)?.color) ||
    "silver"
  // The server has no filter for untracked trials, and the shared charts link every group
  // or none.
  const canOpenAll = grouping !== "batch" || groups.every(isTracked)
  const openGroup = canOpenAll
    ? (key: string) =>
        navigate("/failures", { filters: { [grouping]: key, ...rangeFilter } })
    : undefined
  const openByLabel =
    openGroup &&
    ((label: string) =>
      openGroup(groups.find((group) => group.label === label)!.key))

  switch (type) {
    case "scatter": {
      const x = secondMeasure!
      const dots = measureDots(groups, { x, y: measureId }, colorOf, {
        summary,
        threshold,
      })
      if (dots.length === 0) {
        const missing = [measureId, x].find(
          (id) => measureValue(trials, id) === null
        )
        return (
          <NothingToDraw>
            {missing ? NO_VALUE[missing] : `No ${grouping} has both figures`}
          </NothingToDraw>
        )
      }
      return (
        <ScatterDots
          dots={dots}
          trials={trials}
          itemsName={GROUPING_PLURALS[grouping]}
          xMeasure={measureIn(x, currency)}
          yMeasure={measure}
          hasAxes={isExpanded}
          onDotClick={openByLabel}
        />
      )
    }
    case "strip":
      if (measureValue(trials, "average-cost") === null) {
        return <NothingToDraw>{NO_VALUE["average-cost"]}</NothingToDraw>
      }
      return (
        <TrialStrip
          {...{ name, groups, colorOf, currency }}
          onTrialOpen={openTrial}
        />
      )
    case "range":
      return (
        <RangeDots
          {...{ name, groups, colorOf, summary, threshold }}
          onOpen={openGroup}
        />
      )
    case "radar":
      return (
        <RadarView
          trials={trials}
          {...radarChoice(trials, series, null)}
          onTaskOpen={openGroup}
        />
      )
    case "split":
      return <OutcomeSplits {...{ name, groups }} onOpen={openGroup} />
    case "bar":
      if (measureId === "failures") {
        return (
          <Centred>
            <CheckBars
              checks={groups.map(({ label, trials: own }) => ({
                name: label,
                fail: own.filter(({ verdict }) => verdict === "fail").length,
                uncertain: own.filter(({ verdict }) => verdict === "uncertain")
                  .length,
              }))}
              onBarClick={openByLabel}
              clickLabel={({ name: label }) => `Open the trials of ${label}`}
            />
          </Centred>
        )
      }
      return (
        <GroupBars
          {...{ name, groups, colorOf, summary, threshold, measureId, measure }}
          onOpen={openGroup}
        />
      )
  }
}

const isTracked = ({ key }: TrialGroup) => key !== UNTRACKED

const NO_VALUE: Record<MeasureId, string> = {
  "pass-rate": "No graded trials",
  "average-cost": "No trial has a recorded cost",
  trials: "No trials",
  failures: "No trials",
}

/** A check's bars and dots open nothing: no route lists the trials a check ran on. */
function CheckChart({
  chart: { type, measure: measureId, secondMeasure },
  data: { filteredSummary, filters, currency },
  isExpanded,
}: {
  chart: ChartDefinition
  data: DashboardData
  isExpanded: boolean
}) {
  const checks = checkCounts(filteredSummary, filters)
  if (checks.length === 0) {
    return <NothingToDraw>No check has a result</NothingToDraw>
  }
  const measure = measureIn(measureId, currency)
  const valueOf = (check: (typeof checks)[number], id: MeasureId) =>
    id === "failures" ? failedOf(check) : check.ran

  if (type === "scatter") {
    return (
      <ScatterDots
        dots={checks.map((check) => ({
          config: check.name,
          color: "silver",
          x: valueOf(check, secondMeasure!),
          y: valueOf(check, measureId),
        }))}
        itemsName={GROUPING_PLURALS.check}
        xMeasure={measureIn(secondMeasure!, currency)}
        yMeasure={measure}
        hasAxes={isExpanded}
      />
    )
  }
  if (measureId === "failures") {
    return (
      <Centred>
        <CheckBars checks={checks} note={BY_CHECK_NOTE} />
      </Centred>
    )
  }
  return (
    <ValueBars
      name="Trials each check ran on"
      measure={measure}
      bars={checks.map((check) => ({
        key: check.name,
        label: check.name,
        color: "silver",
        value: check.ran,
        details: [["failed", String(check.fail)]],
      }))}
    />
  )
}

const Centred = ({ children }: { children: ReactNode }) => (
  <div className="flex h-full min-h-0 flex-col justify-center">{children}</div>
)
