import { type RefObject, useMemo, useState } from "react"

import type { TrialListItem } from "@/lib/api"
import { useIsHidden } from "@/lib/prune"

import { ChartDialog } from "./ChartDialog"
import { FailureBars } from "./charts/FailureBars"
import { PASS_RATE } from "./charts/measure"
import { MOST_NAMED_LINES } from "./charts/PassRateLine"
import { TrialStrips } from "./charts/TrialStrips"
import { LineLegend } from "./LineLegend"
import { NothingToDraw } from "./NothingToDraw"
import { SeriesPicker } from "./SeriesPicker"
import { SegmentedControl } from "./TimeRangeControl"
import { type LineChartOptions, useLineChart } from "./useLineChart"
import {
  CHART_FORMS,
  type ChartForm,
  openingForm,
  TRIALS_HINT,
} from "./charts/chartForm"

/**
 * A line chart at full size. A pass rate can also be drawn as failure bars or trial strips.
 * The form, the range and the picked series are the dialog's own state, and start over each
 * time it opens, so that it opens on the series its tile names and in the tile's form.
 */
export function LineChartDialog({
  open,
  onOpenChange,
  originRef,
  title,
  trials,
  tileForm,
  ...options
}: Omit<LineChartOptions, "name"> & {
  /** Those behind the points, for the pass rates in the choice of configs. */
  trials: TrialListItem[]
  /** The form the tile shows, to open on. Without one, the opening rule picks. */
  tileForm?: ChartForm
  open: boolean
  onOpenChange: (open: boolean) => void
  /** The tile it grows from and shrinks back to. */
  originRef: RefObject<Element | null>
  title: string
}) {
  const { range, selection, shownPoints, chart, reset } = useLineChart({
    ...options,
    name: title,
  })
  // The chart's range counts back from its newest batch, which can be older than the newest
  // trial, so the pass rates start where the chart does.
  const chartStart = Date.parse(shownPoints[0]?.startedAt)
  const trialsInRange = useMemo(
    () =>
      range.value === "all"
        ? trials
        : trials.filter((trial) => Date.parse(trial.started_at) >= chartStart),
    [trials, range.value, chartStart]
  )

  const hasForms = (options.measure ?? PASS_RATE).name === PASS_RATE.name
  // From every batch and the series a dialog opens with, so that a pick made later does not
  // change the form under the reader.
  const firstForm = (): ChartForm => {
    if (!hasForms) return "lines"
    const named = options.series.slice(0, MOST_NAMED_LINES)
    const configs = named.map(({ config }) => config)
    return tileForm ?? openingForm(options.points, configs)
  }
  const [form, setForm] = useState(firstForm)
  // With its button pruned, the form could not be left or recognised.
  const isFailuresHidden = useIsHidden("passrate.form.failures")
  const shownForm = isFailuresHidden && form === "failures" ? "trials" : form

  // On opening, since on closing the chart would change while the dialog shrinks away.
  const [wasOpen, setWasOpen] = useState(open)
  if (open !== wasOpen) {
    setWasOpen(open)
    if (open) {
      reset()
      setForm(firstForm())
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
          <SeriesPicker
            series={options.series}
            {...selection}
            trials={trialsInRange}
          />
        </>
      }
      legend={
        <>
          {/* A trial strip is named at the start of its row. */}
          {shownForm !== "trials" && (
            <LineLegend series={selection.picked} limit={Infinity} />
          )}
          {shownForm === "trials" ? (
            <p className="font-mono text-xs text-muted">{TRIALS_HINT}</p>
          ) : (
            onPointClick && (
              <p className="ml-auto font-mono text-xs text-muted">
                {shownForm === "lines"
                  ? "click a point to open its trials"
                  : "share not passed; click a bar or shape to open its trials"}
              </p>
            )
          )}
        </>
      }
    >
      {shownForm === "lines" ? (
        chart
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
