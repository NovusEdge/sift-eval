import { type ReactNode, useMemo, useRef, useState } from "react"

import { rgb, usePalette } from "@/components/dither-kit/palette"
import { ChartDialog } from "@/components/sift/ChartDialog"
import { ConsistencyBars } from "@/components/sift/charts/ConsistencyBars"
import { averageCostIn } from "@/components/sift/charts/measure"
import {
  type ChartSeries,
  PassRateLine,
} from "@/components/sift/charts/PassRateLine"
import { ScatterDots } from "@/components/sift/charts/ScatterDots"
import {
  itemsInRange,
  type TimeRangeId,
} from "@/components/sift/charts/timeRange"
import { formatPercent } from "@/components/sift/format"
import { LineChartDialog } from "@/components/sift/LineChartDialog"
import { Tile } from "@/components/sift/Tile"
import type { TrialListItem } from "@/lib/api"
import { consistencyByConfig } from "@/lib/data/consistency"
import type { Currency } from "@/lib/data/cost"
import type { ShakyTrials } from "@/lib/data/passRate"
import { passRateSeries } from "@/lib/data/series"
import { type Filters, useFilters } from "@/lib/filters"
import { navigate } from "@/lib/route"
import { cn } from "@/lib/utils"

import { costDots, rangeStartDay } from "./figures"

const openTrials = (filters: Filters) => navigate("/failures", { filters })

const leadOf = (series: ChartSeries[]) =>
  series.find(({ color }) => color === "accent")?.config

type ChartTileProps = {
  trials: TrialListItem[]
  /** The configs among the trials, with their styles. */
  series: ChartSeries[]
  className?: string
}

export function PassRateTile({
  trials,
  series,
  leadPreviousRate,
  className,
}: ChartTileProps & {
  /** The lead config's pass rate in its previous batch, a dashed line in the dialog. */
  leadPreviousRate: number | null
}) {
  const tileRef = useRef<HTMLElement>(null)
  const [isOpen, setIsOpen] = useState(false)
  // Untracked trials come from any number of runs, so they have no one place in time.
  const points = useMemo(
    () => passRateSeries(trials.filter((trial) => trial.batch_id !== null)),
    [trials]
  )
  const lead = leadOf(series)
  const reference = useMemo(
    () =>
      leadPreviousRate === null
        ? undefined
        : {
            rate: leadPreviousRate,
            label: `${lead}, previous batch ${formatPercent(leadPreviousRate)}`,
          },
    [lead, leadPreviousRate]
  )
  const hasRates = points.some(({ configs }) => Object.keys(configs).length > 0)

  return (
    <Tile
      ref={tileRef}
      title="Pass rate"
      onExpand={hasRates ? () => setIsOpen(true) : undefined}
      actions={hasRates && <Legend series={series} />}
      className={className}
    >
      {hasRates ? (
        <PassRateLine points={points} series={series} />
      ) : (
        <NothingToDraw>No batch with a graded trial</NothingToDraw>
      )}
      <LineChartDialog
        open={isOpen}
        onOpenChange={setIsOpen}
        originRef={tileRef}
        title="Pass rate"
        points={points}
        series={series}
        reference={reference}
        onPointClick={(config, index) =>
          openTrials({ config, batch: points[index].batchId })
        }
      />
    </Tile>
  )
}

export function CostTile({
  trials,
  series,
  summary,
  threshold,
  currency,
  className,
}: ChartTileProps & {
  summary: ShakyTrials
  /** A share: 5 points is 0.05. */
  threshold: number
  currency: Currency
}) {
  const costMeasure = averageCostIn(currency)
  const dotsOf = (shown: TrialListItem[]) =>
    costDots(shown, series, summary, threshold)
  return (
    <TrialsChartTile
      title="Pass rate against cost"
      trials={trials}
      nothingToDraw={
        dotsOf(trials).length === 0 && "No graded trials with a recorded cost"
      }
      className={className}
      chartOf={(shown, { isExpanded, rangeFilter }) => (
        <ScatterDots
          dots={dotsOf(shown)}
          xMeasure={costMeasure}
          hasAxes={isExpanded}
          onDotClick={(config) => openTrials({ config, ...rangeFilter })}
        />
      )}
    />
  )
}

export function ConsistencyTile({ trials, series, className }: ChartTileProps) {
  return (
    <TrialsChartTile
      title="Consistency"
      trials={trials}
      nothingToDraw={
        consistencyByConfig(trials).length === 0 && "No graded trials"
      }
      className={className}
      chartOf={(shown) => (
        <ConsistencyBars
          rows={consistencyByConfig(shown)}
          show="passes"
          leadConfig={leadOf(series)}
        />
      )}
    />
  )
}

type ChartView = {
  isExpanded: boolean
  /** Added to a link to the trials, for the dialog's time range. An unset `from` is absent. */
  rangeFilter: Filters
}

/** A chart computed from trials: the tile shows all of them, the dialog those in range. */
function TrialsChartTile({
  title,
  trials,
  nothingToDraw,
  className,
  chartOf,
}: {
  title: string
  trials: TrialListItem[]
  /** Stands in for the chart when the trials give it nothing to draw. */
  nothingToDraw: string | false
  className?: string
  chartOf: (shown: TrialListItem[], view: ChartView) => ReactNode
}) {
  const { filters } = useFilters()
  const tileRef = useRef<HTMLElement>(null)
  const [isOpen, setIsOpen] = useState(false)
  const [rangeId, setRangeId] = useState<TimeRangeId>("all")
  const startDay = rangeStartDay(trials, rangeId, filters.from)
  return (
    <Tile
      ref={tileRef}
      title={title}
      onExpand={nothingToDraw ? undefined : () => setIsOpen(true)}
      className={className}
    >
      {nothingToDraw ? (
        <NothingToDraw>{nothingToDraw}</NothingToDraw>
      ) : (
        chartOf(trials, { isExpanded: false, rangeFilter: {} })
      )}
      <ChartDialog
        open={isOpen}
        onOpenChange={setIsOpen}
        originRef={tileRef}
        title={title}
        range={{ value: rangeId, onChange: setRangeId }}
      >
        {chartOf(
          itemsInRange(trials, rangeId, (trial) => trial.started_at),
          { isExpanded: true, rangeFilter: startDay ? { from: startDay } : {} }
        )}
      </ChartDialog>
    </Tile>
  )
}

function NothingToDraw({ children }: { children: ReactNode }) {
  return (
    <p className="flex h-full items-center justify-center text-center text-muted">
      {children}
    </p>
  )
}

function Legend({ series }: { series: ChartSeries[] }) {
  const palette = usePalette()
  return (
    // The limit keeps a long legend from squeezing out the tile's title.
    <ul className="flex max-w-4/5 flex-wrap justify-end gap-x-5 gap-y-1 font-mono text-xs text-muted">
      {series.map(({ config, color, isDotted }) => (
        <li
          key={config}
          className={cn(
            "flex items-center gap-1.5",
            color === "accent" && "text-accent"
          )}
        >
          <span
            className={cn("w-3 border-t-2", isDotted && "border-dotted")}
            style={{ borderColor: rgb(palette[color].fill) }}
          />
          {config}
        </li>
      ))}
    </ul>
  )
}
