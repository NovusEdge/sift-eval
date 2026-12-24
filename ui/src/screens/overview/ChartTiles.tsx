import { Maximize2 } from "lucide-react"
import { useMemo, useRef, useState } from "react"

import { BatchesDialog } from "@/components/sift/BatchesDialog"
import { averageCostIn } from "@/components/sift/charts/measure"
import {
  CHART_FORMS,
  chosenForm,
  TRIALS_HINT,
  useStoredForm,
} from "@/components/sift/charts/chartForm"
import { FailureBars } from "@/components/sift/charts/FailureBars"
import {
  type ChartSeries,
  MOST_NAMED_LINES,
  PassRateLine,
} from "@/components/sift/charts/PassRateLine"
import { ScatterDots } from "@/components/sift/charts/ScatterDots"
import { TrialStrips } from "@/components/sift/charts/TrialStrips"
import { ExpandingTile } from "@/components/sift/ExpandingTile"
import { LineLegend } from "@/components/sift/LineLegend"
import { NothingToDraw } from "@/components/sift/NothingToDraw"
import { SymbolButton } from "@/components/sift/SymbolButton"
import { Tile } from "@/components/sift/Tile"
import { SegmentedControl } from "@/components/sift/TimeRangeControl"
import type { TrialListItem } from "@/lib/api"
import type { Currency } from "@/lib/data/cost"
import { isGraded, type ShakyTrials } from "@/lib/data/passRate"
import { passRateSeries } from "@/lib/data/series"
import { useIsHidden } from "@/lib/prune"
import { navigate } from "@/lib/route"
import { useEvalData } from "@/shell/evalData"

import { costDots, type LastBatch } from "./figures"

type ChartTileProps = {
  trials: TrialListItem[]
  /** The configs among the trials, with their styles. */
  series: ChartSeries[]
  className?: string
}

/** What the tile and its dialog draw from. */
function usePassRate(trials: TrialListItem[], series: ChartSeries[]) {
  // Untracked trials come from any number of runs, so they have no one place in time.
  const points = useMemo(
    () => passRateSeries(trials.filter((trial) => trial.batch_id !== null)),
    [trials]
  )
  // Those the legend names; the other forms draw no more than them.
  const named = useMemo(() => series.slice(0, MOST_NAMED_LINES), [series])
  const evalName = useEvalData().summary.data?.suite
  const [storedForm, saveForm] = useStoredForm(evalName)
  const chosen = chosenForm(
    storedForm,
    points,
    named.map(({ config }) => config)
  )
  // With its button pruned, the form could not be left or recognised.
  const isFailuresHidden = useIsHidden("passrate.form.failures")
  const form = isFailuresHidden && chosen === "failures" ? "trials" : chosen
  return { points, named, form, saveForm }
}

/**
 * The way into the pass rate dialog while the tile it opens from is pruned: a button that
 * the table puts in its pass rate header.
 */
export function PassRateExpand({
  trials,
  series,
  leadLastBatch,
}: ChartTileProps & { leadLastBatch: LastBatch | null }) {
  const buttonRef = useRef<HTMLButtonElement>(null)
  const [isOpen, setIsOpen] = useState(false)
  const { points, form } = usePassRate(trials, series)
  if (points.length === 0) return null
  return (
    <>
      <SymbolButton
        ref={buttonRef}
        size="small"
        label="Expand Pass rate"
        className="ml-1 align-middle"
        onClick={() => setIsOpen(true)}
      >
        <Maximize2 />
      </SymbolButton>
      <BatchesDialog
        open={isOpen}
        onOpenChange={setIsOpen}
        originRef={buttonRef}
        title="Pass rate"
        points={points}
        series={series}
        trials={trials}
        tileForm={form}
        previousRate={leadLastBatch?.previousRate ?? null}
        previousTrials={leadLastBatch?.previous.trials.filter(isGraded).length}
      />
    </>
  )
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
  const { points, named, form, saveForm } = usePassRate(trials, series)
  const hasRates = points.length > 0

  return (
    <Tile
      data-block="overview.trend"
      ref={tileRef}
      title="Pass rate"
      onExpand={hasRates ? () => setIsOpen(true) : undefined}
      actions={
        hasRates && (
          // The limit keeps a long legend from squeezing out the tile's title.
          <div className="flex max-w-4/5 min-w-0 items-center justify-end gap-4">
            {/* A trial strip is named at the start of its row. */}
            {form !== "trials" && (
              // Only the lines draw those past the named ones, faint.
              <LineLegend
                series={form === "lines" ? series : named}
                className="min-w-0 justify-end"
              />
            )}
            <SegmentedControl
              size="sm"
              name="Chart form"
              items={CHART_FORMS}
              value={form}
              onChange={saveForm}
            />
          </div>
        )
      }
      className={className}
    >
      {!hasRates ? (
        <NothingToDraw>No batch with a graded trial</NothingToDraw>
      ) : form === "lines" ? (
        <PassRateLine points={points} series={series} />
      ) : (
        <div className="flex size-full flex-col gap-1">
          <div className="min-h-0 flex-1">
            {form === "failures" ? (
              <FailureBars points={points} series={named} trials={trials} />
            ) : (
              <TrialStrips series={named} trials={trials} isDense />
            )}
          </div>
          <p className="truncate font-mono text-xs text-muted">
            {form === "failures" ? "share not passed" : TRIALS_HINT}
          </p>
        </div>
      )}
      <BatchesDialog
        open={isOpen}
        onOpenChange={setIsOpen}
        originRef={tileRef}
        title="Pass rate"
        points={points}
        series={series}
        trials={trials}
        tileForm={form}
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
      data-block="overview.cost-scatter"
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
            trials={shown}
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
