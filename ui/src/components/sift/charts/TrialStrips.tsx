import { memo, useEffect, useMemo, useRef } from "react"

import { CELL, paintColumn } from "@/components/dither-kit/dither-paint"
import { rgb, type Seed, usePalette } from "@/components/dither-kit/palette"
import { useChartDimensions } from "@/components/dither-kit/use-chart-dimensions"
import type { TrialListItem, TrialVerdict } from "@/lib/api"
import { failuresGrid } from "@/lib/data/grid"
import { groupBy } from "@/lib/data/groupBy"
import { isGraded, suitePassRate } from "@/lib/data/passRate"
import { navigate, trialPath } from "@/lib/route"
import { cn } from "@/lib/utils"

import { batchLabel, formatDay, formatPercent } from "../format"
import { NotDrawnCount } from "../newestMarks"
import { useTrialHoverCard } from "../useTrialHoverCard"
import { VERDICT_LABEL } from "../VerdictMark"
import type { ChartSeries } from "./PassRateLine"
import { SeriesSwatch } from "./SeriesShape"
import { CELL_WIDTH, type Strip, trialStrip } from "./trialForms"
import { nextMarkByPosition, useMarkNavigation } from "./useMarkNavigation"

/** A row's height, which a failed trial fills; the others are shorter. */
const HEIGHT = 24
const PASS_HEIGHT = 16

// A passed trial is painted on the row's canvas. The others differ from it in shape as well as
// in colour, as VerdictMark draws them.
const NO_VERDICT = "h-4 rounded-[2px] border border-dashed border-muted"
const SHAPE: Record<TrialVerdict, string> = {
  pass: "h-4",
  fail: "h-6 bg-fail",
  uncertain: "h-4 rounded-[2px] border-2 border-undecided",
  error: NO_VERDICT,
  ungraded: NO_VERDICT,
}

const RATE_MEANING =
  "The mean of each task's pass rate. The count beside it is of trials, so the two can differ."

/** One array for every config without a trial, so that its row is not rendered again. */
const NO_TRIALS: TrialListItem[] = []

/** A row for each config, in the order of `series`, with a mark for each of its trials. */
export function TrialStrips({
  series,
  trials,
  isDense = false,
}: {
  series: ChartSeries[]
  /** Those in the chart's time range. */
  trials: TrialListItem[]
  /** Shorter rows, so that five and their heading fit in a tile. */
  isDense?: boolean
}) {
  const { ref: stripColumnRef, size } = useChartDimensions<HTMLSpanElement>()
  const { hoverProps, card } = useTrialHoverCard(trials)
  const trialsOf = useMemo(
    () => groupBy(trials, (trial) => trial.config_slug),
    [trials]
  )
  const repeatOf = useMemo(() => {
    const places = new Map<string, string>()
    for (const { cells } of failuresGrid(trials).rows) {
      for (const cell of cells) {
        cell.trials.forEach(({ trial_id }, i) =>
          places.set(trial_id, `repeat ${i + 1} of ${cell.trials.length}`)
        )
      }
    }
    return places
  }, [trials])

  return (
    <div
      role="group"
      aria-label="Trials by config"
      className="flex size-full min-h-0 flex-col font-mono text-sm"
    >
      {/* The padding keeps a focus outline inside the scrolling box. */}
      <ul
        className={cn(
          "-m-1 grid max-h-full [scrollbar-width:thin] grid-cols-[fit-content(35%)_minmax(0,1fr)_auto_auto] gap-x-4 overflow-y-auto p-1",
          isDense ? "auto-rows-[2rem]" : "auto-rows-[2.25rem]"
        )}
        {...hoverProps}
      >
        <li
          aria-hidden
          className="col-span-4 grid grid-cols-subgrid items-end pb-1 text-xs text-muted"
        >
          <span />
          <span ref={stripColumnRef} />
          <span className="text-right">passed</span>
          <span className="text-right">rate</span>
        </li>
        {series.map((entry) => (
          <StripRow
            key={entry.config}
            entry={entry}
            trials={trialsOf.get(entry.config) ?? NO_TRIALS}
            width={size.width}
            repeatOf={repeatOf}
          />
        ))}
      </ul>
      {card}
    </div>
  )
}

// Memoised because the hover card's state is the chart's: each mark the pointer crosses would
// otherwise render and repaint every strip again.
const StripRow = memo(function StripRow({
  entry: { config, color, shape, isDotted },
  trials,
  width,
  repeatOf,
}: {
  entry: ChartSeries
  trials: TrialListItem[]
  /** Of the strip column, in px. */
  width: number
  repeatOf: Map<string, string>
}) {
  const palette = usePalette()
  const strip = useMemo(() => trialStrip(trials, width), [trials, width])
  const { tabIndexOf, navigationProps } = useMarkNavigation(
    strip.marks.map(({ trial }) => trial.trial_id),
    nextMarkByPosition
  )
  const passed = trials.filter(({ verdict }) => verdict === "pass").length
  const graded = trials.filter(isGraded).length
  const rate = suitePassRate(trials)

  return (
    <li className="col-span-4 grid grid-cols-subgrid items-center">
      <span className="flex min-w-0 items-center gap-2" title={config}>
        <SeriesSwatch
          shape={shape}
          isDotted={isDotted}
          color={rgb(palette[color].fill)}
        />
        <span className="truncate">{config}</span>
      </span>
      <div className="flex min-w-0 items-center gap-2" {...navigationProps}>
        <NotDrawnCount count={strip.notDrawn} />
        <div
          className="relative shrink-0"
          style={{ width: strip.width, height: HEIGHT }}
        >
          <PassCells strip={strip} seed={palette[color]} />
          <ul data-mark-row aria-label={`${config} trials`}>
            {strip.marks.map(({ trial, x }) => (
              <li
                key={trial.trial_id}
                data-mark-id={trial.trial_id}
                data-trial-id={trial.trial_id}
                className="absolute inset-y-0"
                // The button is a pixel wider on each side, which closes the gaps to aim at.
                style={{ left: x - 1, width: CELL_WIDTH + 2 }}
              >
                <button
                  type="button"
                  aria-label={`Open ${trial.task} with ${config}, ${repeatOf.get(trial.trial_id)}, ${trial.batch_id ? batchLabel(trial.batch_id, trial.batch_name) : "no batch"}, ${formatDay(trial.started_at)}: ${VERDICT_LABEL[trial.verdict]}`}
                  tabIndex={tabIndexOf(trial.trial_id)}
                  onClick={() =>
                    navigate(trialPath(trial.task, config, trial.trial_id))
                  }
                  className="flex size-full cursor-pointer items-center justify-center rounded-[2px] outline-ring hover:outline-1 focus-visible:outline-2"
                >
                  <span
                    className={cn(SHAPE[trial.verdict])}
                    style={{ width: CELL_WIDTH }}
                  />
                </button>
              </li>
            ))}
          </ul>
        </div>
      </div>
      <span className="text-right whitespace-nowrap">
        {graded > 0 ? `${passed} of ${graded}` : "?"}
        <span className="sr-only"> trials passed</span>
      </span>
      <span className="text-right text-muted" title={RATE_MEANING}>
        {rate === null ? "?" : formatPercent(rate)}
      </span>
    </li>
  )
})

/** The passed trials of a row, on one canvas with the dither of the other charts. */
function PassCells({ strip, seed }: { strip: Strip; seed: Seed }) {
  const ref = useRef<HTMLCanvasElement>(null)
  const cols = strip.width / CELL
  const rows = HEIGHT / CELL

  useEffect(() => {
    const context = ref.current?.getContext("2d")
    if (!context || cols <= 0) return
    const image = context.createImageData(cols, rows)
    const top = (HEIGHT - PASS_HEIGHT) / 2 / CELL
    for (const { trial, x } of strip.marks) {
      if (trial.verdict !== "pass") continue
      for (let col = x / CELL; col < (x + CELL_WIDTH) / CELL; col++) {
        paintColumn(image, col, top, rows - top, seed, {
          variant: "gradient",
          intensity: 0,
          dim: 1,
          stacked: true,
        })
      }
    }
    context.putImageData(image, 0, 0)
  }, [strip, seed, cols, rows])

  if (cols <= 0) return null
  return (
    <canvas
      ref={ref}
      width={cols}
      height={rows}
      aria-hidden
      className="pointer-events-none absolute inset-0 size-full [image-rendering:pixelated]"
    />
  )
}
