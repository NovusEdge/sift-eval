import { type ReactNode, type RefObject, useMemo, useState } from "react"

import type { TrialListItem } from "@/lib/api"
import type { SeriesPoint } from "@/lib/data/series"
import { useIsHidden } from "@/lib/prune"

import { trialsFromFirstPoint } from "./charts/timeRange"

import { ChartDialog } from "./ChartDialog"
import { FailureBars } from "./charts/FailureBars"
import { PASS_RATE } from "./charts/measure"
import { TrialStrips } from "./charts/TrialStrips"
import { LineLegend } from "./LineLegend"
import { NothingToDraw } from "./NothingToDraw"
import { SeriesPicker } from "./SeriesPicker"
import { SegmentedControl } from "./TimeRangeControl"
import { type LineChartOptions, useLineChart } from "./useLineChart"
import { CHART_FORMS, type ChartForm, TRIALS_HINT } from "./charts/chartForm"

/**
 * A measure over batches at full size, as a lane for every series. A pass rate can also be
 * drawn as failure bars or trial strips, of the picked series. The form, the range and the
 * pick are the dialog's own state, and start over each time it opens.
 */
export function LineChartDialog({
  open,
  onOpenChange,
  originRef,
  title,
  trials,
  lanes,
  ...options
}: Omit<LineChartOptions, "name" | "reference"> & {
  /** Those behind the points, for the pass rates in the choice of configs. */
  trials: TrialListItem[]
  /** Draws the lanes over the points and trials of the chosen time range. */
  lanes: (points: SeriesPoint[], trials: TrialListItem[]) => ReactNode
  open: boolean
  onOpenChange: (open: boolean) => void
  /** The tile it grows from and shrinks back to. */
  originRef: RefObject<Element | null>
  title: string
}) {
  const { range, selection, shownPoints, reset } = useLineChart(options)
  const trialsInRange = useMemo(
    () => trialsFromFirstPoint(trials, range.value, shownPoints),
    [trials, range.value, shownPoints]
  )

  const hasForms = (options.measure ?? PASS_RATE).name === PASS_RATE.name
  // The lanes are what the tile shows, so the dialog opens on them.
  const [form, setForm] = useState<ChartForm>("lines")
  // With its button pruned, the form could not be left or recognised.
  const isFailuresHidden = useIsHidden("passrate.form.failures")
  const shownForm = isFailuresHidden && form === "failures" ? "trials" : form

  // On opening, since on closing the chart would change while the dialog shrinks away.
  const [wasOpen, setWasOpen] = useState(open)
  if (open !== wasOpen) {
    setWasOpen(open)
    if (open) {
      reset()
      setForm("lines")
    }
  }

  const { onPointClick, points } = options
  const hasNoPick = selection.picked.length === 0 && options.series.length > 0

  return (
    <ChartDialog
      open={open}
      onOpenChange={onOpenChange}
      originRef={originRef}
      title={title}
      range={range}
      controls={
        <>
          {hasForms && (
            <SegmentedControl
              name="Chart form"
              items={CHART_FORMS}
              value={shownForm}
              onChange={setForm}
            />
          )}
          {/* The lanes are every series, so there is nothing to pick for them. */}
          {shownForm !== "lines" && (
            <SeriesPicker
              series={options.series}
              {...selection}
              trials={trialsInRange}
            />
          )}
        </>
      }
      legend={
        <>
          {/* A trial strip and a lane are named at the start of their rows. */}
          {shownForm === "failures" && (
            <LineLegend series={selection.picked} limit={Infinity} />
          )}
          {shownForm === "trials" ? (
            <p className="font-mono text-xs text-muted">{TRIALS_HINT}</p>
          ) : (
            shownForm === "failures" &&
            onPointClick && (
              <p className="ml-auto font-mono text-xs text-muted">
                share not passed; click a bar or shape to open its trials
              </p>
            )
          )}
        </>
      }
    >
      {shownForm === "lines" ? (
        lanes(shownPoints, trialsInRange)
      ) : hasNoPick ? (
        <NothingToDraw>No config picked</NothingToDraw>
      ) : shownForm === "failures" ? (
        <FailureBars
          points={shownPoints}
          series={selection.picked}
          trials={trials}
          onOpen={
            onPointClick &&
            ((config, batchId) =>
              onPointClick(
                config,
                points.findIndex((point) => point.batchId === batchId)
              ))
          }
        />
      ) : (
        <TrialStrips series={selection.picked} trials={trialsInRange} />
      )}
    </ChartDialog>
  )
}
