import { useMemo, useState } from "react"

import { Bar, Grid } from "@/components/dither-kit"
import { BarCanvas } from "@/components/dither-kit/bar-canvas"
import { CartesianRoot } from "@/components/dither-kit/cartesian-root"
import {
  type ChartConfig,
  ChartContext,
  type ChartContextValue,
  useChart,
} from "@/components/dither-kit/chart-context"
import { rgb } from "@/components/dither-kit/palette"
import { XAxis } from "@/components/dither-kit/x-axis"
import { YAxis } from "@/components/dither-kit/y-axis"
import type { TrialListItem } from "@/lib/api"
import type { SeriesPoint } from "@/lib/data/series"

import { BatchCaption } from "../BatchCaption"
import { batchLabel, formatDay, formatPercent } from "../format"
import { BatchAxis, type ChartSeries } from "./PassRateLine"
import { pointAfterKey, startLabels } from "./points"
import { Readout } from "./Readout"
import { SeriesSwatch, ShapePath } from "./SeriesShape"
import {
  type BatchOutcome,
  type FailureBatch,
  failureBatches,
} from "./trialForms"
import { useMarkNavigation } from "./useMarkNavigation"

/** The axis ends here or above, so that one slip does not fill the chart. */
const LEAST_AXIS = 0.1

const WIDEST_BAR = 28
/** Between a bar's top and the middle of its shape. */
const SHAPE_LIFT = 7
const LEAST_TARGET_HEIGHT = 24

/**
 * The share of trials not passed, a group of bars for each batch. A config that ran and failed
 * nothing has its shape on the baseline; one that did not run takes no room.
 */
export function FailureBars({
  points,
  series,
  trials,
  onOpen,
}: {
  /** Oldest first; they give the batches and their order. */
  points: SeriesPoint[]
  series: ChartSeries[]
  trials: TrialListItem[]
  onOpen?: (config: string, batchId: string) => void
}) {
  const batches = useMemo(
    () =>
      failureBatches(
        points,
        series.map(({ config }) => config),
        trials
      ),
    [points, series, trials]
  )
  const rows = useMemo(
    () =>
      batches.map(({ ran }) =>
        Object.fromEntries(
          series.map(({ config }) => [config, ran[config]?.failed ?? null])
        )
      ),
    [batches, series]
  )
  const chartConfig = useMemo(
    () =>
      Object.fromEntries(
        series.map(({ config, color }) => [config, { color }])
      ) as ChartConfig,
    [series]
  )
  const largest = Math.max(
    0,
    ...rows.flatMap((row) => Object.values(row).map((failed) => failed ?? 0))
  )
  const labels = startLabels(batches)
  const labelWidth = Math.max(0, ...labels.map(({ length }) => length)) * 7.2
  const overhang = Math.ceil(labelWidth / 2) + 2
  const [focused, setFocused] = useState<number | null>(null)

  return (
    <div
      role="group"
      aria-label="Share of trials not passed, by batch"
      className="size-full min-h-0 [&_svg_text]:text-xs"
    >
      <CartesianRoot
        chartType="bar"
        Canvas={PackedBars}
        data={rows}
        config={chartConfig}
        yMax={Math.max(LEAST_AXIS, largest)}
        animate={false}
        margins={{
          top: 16,
          right: Math.max(24, overhang),
          bottom: 28,
          left: Math.max(56, overhang),
        }}
      >
        <Grid strokeDasharray="none" />
        {series.map(({ config }) => (
          <Bar key={config} dataKey={config} variant="gradient" />
        ))}
        <YAxis tickFormatter={formatPercent} />
        {/* dither-kit's XAxis counts rows, and there are none without a batch. */}
        {batches.length > 0 ? (
          <BatchAxis labels={labels} labelWidth={labelWidth} />
        ) : (
          <XAxis tickFormatter={() => ""} />
        )}
        <Shapes series={series} />
        <BatchReadout
          batches={batches}
          series={series}
          focusedIndex={focused}
        />
        <BarButtons
          batches={batches}
          labels={labels}
          series={series}
          onOpen={onOpen}
          onFocusChange={setFocused}
        />
      </CartesianRoot>
    </div>
  )
}

/**
 * The place of a config's bar among those that ran in the batch. dither-kit's own slots give
 * every series a place in every batch, which with two dozen configs leaves bars 3px wide and
 * makes an absent config look like one that failed nothing.
 */
function packedSlot(chart: ChartContextValue, index: number, config: string) {
  const ran = chart.configKeys.filter((key) => chart.data[index]?.[key] != null)
  const width = Math.min(WIDEST_BAR, chart.bandwidth / Math.max(ran.length, 1))
  const left = chart.xCenter(index) - (ran.length * width) / 2
  const x = left + ran.indexOf(config) * width
  return { x: x + width * 0.08, width: width * 0.84 }
}

function PackedBars() {
  const chart = useChart()
  return (
    <ChartContext
      value={{
        ...chart,
        barSlot: (index, seriesIndex) =>
          packedSlot(chart, index, chart.configKeys[seriesIndex]),
      }}
    >
      <BarCanvas />
    </ChartContext>
  )
}

/** A shape on top of each bar, or on the baseline where nothing failed. */
function Shapes({ series }: { series: ChartSeries[] }) {
  const chart = useChart()
  return chart.data.flatMap((row, index) =>
    series.map(({ config, shape }) => {
      const failed = row[config] as number | null
      if (failed === null) return null
      const { x, width } = packedSlot(chart, index, config)
      return (
        <ShapePath
          key={`${config} ${index}`}
          shape={shape}
          size={Math.min(48, Math.max(14, width * width * 0.7))}
          transform={`translate(${x + width / 2},${chart.y(failed) - SHAPE_LIFT})`}
          fill={rgb(chart.seedOf(config).fill)}
        />
      )
    })
  )
}

const describe = ({ failed, passed, graded }: BatchOutcome) =>
  failed === null
    ? "no graded trial"
    : `${formatPercent(failed)} not passed, ${passed} of ${graded} passed`

function BatchReadout({
  batches,
  series,
  focusedIndex,
}: {
  batches: FailureBatch[]
  series: ChartSeries[]
  focusedIndex: number | null
}) {
  const { hoverIndex, xCenter, plot, margins, seedOf, ready } = useChart()
  const activeIndex = hoverIndex ?? focusedIndex
  const batch = activeIndex === null ? undefined : batches[activeIndex]
  if (activeIndex === null || !batch || !ready) return null

  return (
    <Readout
      x={margins.left + xCenter(activeIndex)}
      width={margins.left + plot.width + margins.right}
      vertical={{ top: margins.top }}
      className="grid-cols-[1fr_auto_auto]"
    >
      <span className="col-span-3 text-xs text-muted">
        <BatchCaption
          batchId={batch.batchId}
          name={batch.name}
          startedAt={batch.startedAt}
        />
      </span>
      {series.map(({ config, shape, isDotted }) => {
        const own = batch.ran[config]
        if (!own) return null
        const color = rgb(seedOf(config).fill)
        return (
          <div key={config} className="contents">
            <span className="flex items-center gap-1.5" style={{ color }}>
              <SeriesSwatch shape={shape} isDotted={isDotted} color={color} />
              {config}
            </span>
            <span className="text-right">
              {own.failed === null ? "?" : formatPercent(own.failed)}
            </span>
            <span className="text-right text-muted">
              {own.failed === null
                ? "no graded trial"
                : `${own.passed} of ${own.graded} passed`}
            </span>
          </div>
        )
      })}
      <span className="col-span-3 text-xs text-muted">share not passed</span>
    </Readout>
  )
}

BatchReadout.chartLayer = "dom" as const

/**
 * A target over each bar and its shape. With `onOpen` they are buttons and one tab stop: left
 * and right keep the config, up and down keep the batch or go to the nearest one the next
 * config ran in. Without it there is nothing to press, and they only name their bar.
 */
function BarButtons({
  batches,
  labels,
  series,
  onOpen,
  onFocusChange,
}: {
  batches: FailureBatch[]
  labels: string[]
  series: ChartSeries[]
  onOpen?: (config: string, batchId: string) => void
  onFocusChange: (index: number | null) => void
}) {
  const chart = useChart()
  const bars = batches.flatMap((batch, index) =>
    series.flatMap(({ config }) => {
      const own = batch.ran[config]
      if (!own || own.failed === null) return []
      return [{ id: `${index} ${config}`, index, config, own, batch }]
    })
  )
  const points = batches.map(({ batchId, startedAt, ran }) => ({
    batchId,
    startedAt,
    configs: Object.fromEntries(
      Object.entries(ran).flatMap(([config, { failed, graded }]) =>
        failed === null ? [] : [[config, { rate: failed, trials: graded }]]
      )
    ),
  }))
  const { tabIndexOf, navigationProps } = useMarkNavigation(
    bars.map(({ id }) => id),
    (id, key) => {
      const bar = bars.find((candidate) => candidate.id === id)
      if (!bar) return null
      const configs = series.map(({ config }) => config)
      const next = pointAfterKey(points, configs, bar, key)
      return next && `${next.index} ${next.config}`
    }
  )
  if (!chart.ready) return null
  const floor = chart.y(0)

  return (
    <div {...navigationProps}>
      {bars.map(({ id, index, config, own, batch }) => {
        const { x, width } = packedSlot(chart, index, config)
        const height = Math.max(
          LEAST_TARGET_HEIGHT,
          floor - chart.y(own.failed!) + SHAPE_LIFT * 2
        )
        // The axis label of a named batch is its name, possibly cut.
        const batchText = batch.name
          ? `${batch.name}, ${formatDay(batch.startedAt)}`
          : `${labels[index]}, ${batchLabel(batch.batchId)}`
        const label = `${config} trials of ${batchText}: ${describe(own)}`
        const style = {
          left: chart.margins.left + x - width * 0.08,
          width: width / 0.84,
          top: chart.margins.top + floor - height,
          height,
        }
        return (
          <span key={id} data-mark-id={id}>
            {onOpen ? (
              <button
                type="button"
                title="Open these trials"
                aria-label={`Open the ${label}`}
                tabIndex={tabIndexOf(id)}
                onClick={() => onOpen(config, batch.batchId)}
                onFocus={() => {
                  onFocusChange(index)
                  // Otherwise a resting pointer hides where the keyboard went.
                  chart.setHoverIndex(null)
                }}
                onBlur={() => onFocusChange(null)}
                className="absolute cursor-pointer rounded-sm outline-ring focus-visible:outline-2"
                style={style}
              />
            ) : (
              <span
                role="img"
                aria-label={label}
                className="absolute"
                style={style}
              />
            )}
          </span>
        )
      })}
    </div>
  )
}

BarButtons.chartLayer = "dom" as const
