import { useMemo, useRef, useState } from "react"

import { BatchesDialog } from "@/components/sift/BatchesDialog"
import { ConsistencyBars } from "@/components/sift/charts/ConsistencyBars"
import { averageCostIn } from "@/components/sift/charts/measure"
import {
  type ChartSeries,
  PassRateLine,
} from "@/components/sift/charts/PassRateLine"
import { ScatterDots } from "@/components/sift/charts/ScatterDots"
import { ExpandingTile } from "@/components/sift/ExpandingTile"
import { LineLegend } from "@/components/sift/LineLegend"
import { NothingToDraw } from "@/components/sift/NothingToDraw"
import { Tile } from "@/components/sift/Tile"
import type { TrialListItem } from "@/lib/api"
import { consistencyByConfig } from "@/lib/data/consistency"
import type { Currency } from "@/lib/data/cost"
import { isGraded, type ShakyTrials } from "@/lib/data/passRate"
import { passRateSeries } from "@/lib/data/series"
import { navigate } from "@/lib/route"

import { costDots, type LastBatch } from "./figures"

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
  leadLastBatch,
  className,
}: ChartTileProps & {
  /** The lead config's. Its previous pass rate is a dashed line in the dialog. */
  leadLastBatch: LastBatch | null
}) {
  const tileRef = useRef<HTMLElement>(null)
  const [isOpen, setIsOpen] = useState(false)
  // Untracked trials come from any number of runs, so they have no one place in time.
  const points = useMemo(
    () => passRateSeries(trials.filter((trial) => trial.batch_id !== null)),
    [trials]
  )
  const hasRates = points.length > 0

  return (
    <Tile
      ref={tileRef}
      title="Pass rate"
      onExpand={hasRates ? () => setIsOpen(true) : undefined}
      actions={
        hasRates && (
          // The limit keeps a long legend from squeezing out the tile's title.
          <LineLegend series={series} className="max-w-4/5 justify-end" />
        )
      }
      className={className}
    >
      {hasRates ? (
        <PassRateLine points={points} series={series} />
      ) : (
        <NothingToDraw>No batch with a graded trial</NothingToDraw>
      )}
      <BatchesDialog
        open={isOpen}
        onOpenChange={setIsOpen}
        originRef={tileRef}
        title="Pass rate"
        points={points}
        series={series}
        trials={trials}
        previousRate={leadLastBatch?.previousRate ?? null}
        previousTrials={leadLastBatch?.previous.trials.filter(isGraded).length}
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
  const noDots = "No graded trials with a recorded cost"
  return (
    <ExpandingTile
      title="Pass rate against cost"
      trials={trials}
      nothingToDraw={dotsOf(trials).length === 0 && noDots}
      className={className}
      chartOf={(shown, { isExpanded, rangeFilter }) => {
        const dots = dotsOf(shown)
        if (dots.length === 0) return <NothingToDraw>{noDots}</NothingToDraw>
        return (
          <ScatterDots
            dots={dots}
            xMeasure={costMeasure}
            hasAxes={isExpanded}
            onDotClick={(config) =>
              navigate("/failures", { filters: { config, ...rangeFilter } })
            }
          />
        )
      }}
    />
  )
}

export function ConsistencyTile({ trials, series, className }: ChartTileProps) {
  return (
    <ExpandingTile
      title="Consistency"
      trials={trials}
      nothingToDraw={
        consistencyByConfig(trials).length === 0 && "No graded trials"
      }
      className={className}
      chartOf={(shown, { isExpanded }) => {
        const rows = consistencyByConfig(shown)
        if (rows.length === 0) {
          return <NothingToDraw>No trial has a verdict.</NothingToDraw>
        }
        return (
          <ConsistencyBars
            rows={rows}
            show="passes"
            isExpanded={isExpanded}
            leadConfig={leadOf(series)}
          />
        )
      }}
    />
  )
}
