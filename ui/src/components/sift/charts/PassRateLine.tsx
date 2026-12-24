import { line } from "d3-shape"
import { TriangleAlert } from "lucide-react"
import { type KeyboardEvent, useMemo, useRef, useState } from "react"

import { Area, type DitherColor, Grid } from "@/components/dither-kit"
import { CartesianCanvas } from "@/components/dither-kit/cartesian-canvas"
import { CartesianRoot } from "@/components/dither-kit/cartesian-root"
import {
  type ChartConfig,
  ChartContext,
  useChart,
} from "@/components/dither-kit/chart-context"
import { rgb } from "@/components/dither-kit/palette"
import { XAxis } from "@/components/dither-kit/x-axis"
import { YAxis } from "@/components/dither-kit/y-axis"
import type { SeriesPoint } from "@/lib/data/series"
import { isTooFewGraded } from "@/lib/data/trust"

import { batchLabel, formatDay } from "../format"
import { reasonText } from "../reasonText"
import { type Measure, PASS_RATE } from "./measure"
import {
  bridgeGaps,
  labelStep,
  nearestPoint,
  pointAfterKey,
  type PointPosition,
  startLabels,
} from "./points"
import { Readout } from "./Readout"
import { SeriesSwatch, ShapePath } from "./SeriesShape"

/** One config's line. `accent` marks the lead config. */
export type ChartSeries = {
  /** The config slug, a key of `SeriesPoint.configs`. */
  config: string
  color: Exclude<DitherColor, "pass" | "fail" | "undecided">
  isDotted?: boolean
  /** Marks its points, so that lines can be told apart without their colours. */
  shape?: "circle" | "square" | "triangle" | "diamond" | "cross"
}

export type ReferenceRate = {
  rate: number
  label: string
  /** Puts the warning icon beside the label, which then has to say why. */
  hasWarning?: boolean
}

type Row = Record<string, number | null>

// A series only to dither-kit, which has no setting for how far its y axis reaches. The
// space keeps it apart from every config slug.
const AXIS_REACH_KEY = "axis reach"

/** How far past a series' first and last batch its fill fades out, in percent of the plot. */
const EDGE_FADE = 10

/** Geist Mono at the axis' 12px. */
const LABEL_CHARACTER_WIDTH = 7.2

/** Areas, in px², of a point's shape and of the hovered or focused one. */
const POINT_SIZE = { lead: 60, other: 44 }
const ACTIVE_POINT_SIZE = { lead: 150, other: 120 }

const isLead = ({ color }: { color: DitherColor }) => color === "accent"

/**
 * A tile's header has room for about this many names beside its title, and more lines
 * cannot be told apart. A tile draws the rest faint, and its legend counts them. Only this
 * many get a fill, in a tile and in a dialog.
 */
export const MOST_NAMED_LINES = 5

/**
 * Pass rate for each batch, one line per config. Expects points oldest first. With another
 * `measure`, each point's `rate` holds that measure's value. The y axis of a share runs from
 * 0 to 100%, any other from zero to a round number above the largest value. `series` is in
 * rank order: a tile names the first few, and they get the fills.
 */
export function PassRateLine({
  points,
  series,
  configCount = series.length,
  measure = PASS_RATE,
  name = `${measure.name} by batch`,
  hasAxes = false,
  reference,
  onPointClick,
}: {
  points: SeriesPoint[]
  series: ChartSeries[]
  /** How many series there are with the hidden ones. */
  configCount?: number
  measure?: Measure
  /** What the chart is called where it has a title, for screen readers. */
  name?: string
  hasAxes?: boolean
  reference?: ReferenceRate
  /** `index` is the point's position in `points`. */
  onPointClick?: (config: string, index: number) => void
}) {
  const axisReach = measure.isShare ? 1 : (reference?.rate ?? 0)
  const rows = useMemo(
    () => toRows(points, series, axisReach),
    [points, series, axisReach]
  )
  const chartConfig = useMemo(() => {
    const entries: ChartConfig = { [AXIS_REACH_KEY]: { color: "grey" } }
    for (const { config, color } of series) entries[config] = { color }
    return entries
  }, [series])
  const lead = series.find(isLead)
  // A config on its own that does not lead has a bare line.
  const filled =
    configCount > 1 ? series.slice(0, MOST_NAMED_LINES) : lead ? [lead] : []
  // Without axes this is a tile, whose legend names only the first few lines.
  const faint = hasAxes
    ? []
    : series.slice(MOST_NAMED_LINES).map(({ config }) => config)
  const labels = startLabels(points)
  const labelWidth =
    Math.max(0, ...labels.map(({ length }) => length)) * LABEL_CHARACTER_WIDTH
  // The first and last axis labels are centred on the plot's edges.
  const labelOverhang = Math.ceil(labelWidth / 2) + 2

  // Apart from dither-kit's hover index, which the pointer clears when it leaves the chart.
  const [focused, setFocused] = useState<PointPosition | null>(null)
  // React reports no blur for a focused button that new data removes.
  const focusedIndex =
    focused && isDrawn(points, series, focused) ? focused.index : null

  return (
    <div
      // An image hides what is in it, which is only dither-kit's own image, named "Chart".
      role={onPointClick ? "group" : "img"}
      aria-label={reference ? `${name}. Dashed line: ${reference.label}` : name}
      // dither-kit's axis text is 10px, below the smallest size in the design.
      className="size-full min-h-0 [&_svg_text]:text-xs"
    >
      <CartesianRoot
        chartType="area"
        Canvas={Fills}
        data={rows}
        config={chartConfig}
        animate={false}
        margins={
          hasAxes
            ? {
                top: 8,
                right: Math.max(24, labelOverhang),
                bottom: 28,
                left: Math.max(56, labelOverhang),
              }
            : { top: 8, right: 4, bottom: 4, left: 4 }
        }
      >
        <Grid strokeDasharray="none" />
        {filled.map(({ config }) => (
          <Area key={config} dataKey={config} variant="dotted" />
        ))}
        {hasAxes && <YAxis tickFormatter={measure.format} />}
        {hasAxes && <BatchAxis labels={labels} labelWidth={labelWidth} />}
        {reference && <ReferenceRateLine rate={reference.rate} />}
        <Lines
          points={points}
          // The first in rank is drawn last, on top.
          series={series.toReversed()}
          faint={faint}
          focusedIndex={focusedIndex}
        />
        {/* After the lines, so that none runs through its text. */}
        {reference && (
          <ReferenceRateLabel
            reference={reference}
            leadRate={lead && knownPoints(points, lead.config).at(-1)?.rate}
          />
        )}
        <CrosshairTooltip
          points={points}
          series={series}
          measure={measure}
          isTile={!hasAxes}
          focusedIndex={focusedIndex}
        />
        {onPointClick && (
          <PointButtons
            points={points}
            labels={labels}
            series={series}
            measure={measure}
            onPointClick={onPointClick}
            onFocusChange={setFocused}
          />
        )}
      </CartesianRoot>
    </div>
  )
}

function toRows(
  points: SeriesPoint[],
  series: ChartSeries[],
  /** The value the y axis reaches even when every point is below it. */
  axisReach: number
): Row[] {
  const rows = points.map((): Row => ({ [AXIS_REACH_KEY]: axisReach }))
  for (const { config } of series) {
    const rates = points.map((point) => point.configs[config]?.rate ?? null)
    bridgeGaps(rates).forEach((rate, i) => (rows[i][config] = rate))
  }
  return rows
}

/**
 * One dither-kit canvas for each series with an `<Area>`, because each fill has its own
 * mask. The canvas reads a missing value as zero, so a fill is kept to the batches its
 * series has a rate in. It also thins a fill by its place in `configKeys`, which the
 * placeholder keys (in no band, so never painted) set to the series' rank. The sparser fills
 * come later and so lie on top, where the denser ones show through their gaps.
 */
function Fills() {
  const chart = useChart()
  const { configKeys, seriesSpecs } = chart
  const layers = useMemo(
    () =>
      configKeys
        .filter((key) => key in seriesSpecs)
        .map((key, rank) => ({
          key,
          keys: [...Array.from({ length: rank }, (_, i) => ` ${i}`), key],
        })),
    [configKeys, seriesSpecs]
  )
  return layers.map(({ key, keys }) => (
    <Fill key={key} seriesKey={key} configKeys={keys} />
  ))
}

/** One series' fill on a kit canvas of its own, kept to the places it has a value in. */
export function Fill({
  seriesKey,
  configKeys,
}: {
  seriesKey: string
  configKeys: string[]
}) {
  const chart = useChart()
  const isKnown = chart.data.map((row) => row[seriesKey] !== null)
  if (!isKnown.includes(true)) return null
  // dither-kit centres a lone batch, where the mask below would keep a strip at the left edge.
  if (chart.data.length < 2) return null
  const lastIndex = Math.max(isKnown.length - 1, 1)
  const from = (isKnown.indexOf(true) / lastIndex) * 100
  const to = (isKnown.lastIndexOf(true) / lastIndex) * 100
  // Two fades, both needed. Downwards: dither-kit fills solid at the floor, and the fade
  // keeps the grid and the lines below readable. Sideways: past the series' first and last
  // batch the fill dissolves, where a straight cut left a block.
  const mask = [
    "linear-gradient(to bottom, black, transparent)",
    `linear-gradient(to right, transparent ${from - EDGE_FADE}%, black ${from}%, black ${to}%, transparent ${to + EDGE_FADE}%)`,
  ].join(", ")
  return (
    <div
      className="contents [&>canvas]:[mask-image:var(--fill-mask)] [&>canvas]:[mask-composite:intersect]"
      style={{ "--fill-mask": mask } as object}
    >
      <ChartContext
        // Without a hover index the canvas leaves the crosshair to <Lines>.
        value={{ ...chart, configKeys, hoverIndex: null }}
      >
        <CartesianCanvas />
      </ChartContext>
    </div>
  )
}

export function BatchAxis({
  labels,
  labelWidth,
}: {
  labels: string[]
  /** Of the longest one. */
  labelWidth: number
}) {
  const { plot } = useChart()
  const step = labelStep(labels.length, plot.width, labelWidth)
  return (
    <XAxis
      // dither-kit's own limit is a count, which cannot ask for every step.
      maxTicks={Math.max(labels.length, 1)}
      tickFormatter={(_, i) => (i % step === 0 ? labels[i] : "")}
    />
  )
}

type KnownPoint = { index: number; rate: number; trials: number }

/** The batches the config has a rate in. */
function knownPoints(points: SeriesPoint[], config: string): KnownPoint[] {
  return points.flatMap((point, index) => {
    const own = point.configs[config]
    return own ? [{ index, ...own }] : []
  })
}

/**
 * In place of dither-kit's ReferenceLine, whose label has no outline and cannot be read
 * over the fill.
 */
function ReferenceRateLine({ rate }: { rate: number }) {
  const { y, plot } = useChart()
  // Half a pixel, so that the 1px stroke does not blur over two rows.
  const lineY = Math.round(y(rate)) + 0.5
  return (
    <line
      x1={0}
      x2={plot.width}
      y1={lineY}
      y2={lineY}
      strokeDasharray="6 6"
      className="stroke-muted-foreground"
    />
  )
}

const WARNING_SIZE = 12

function ReferenceRateLabel({
  reference: { rate, label, hasWarning },
  leadRate,
}: {
  reference: ReferenceRate
  /** Where the lead's line ends; the label goes on the other side of the reference. */
  leadRate: number | undefined
}) {
  const { y, plot } = useChart()
  const isLeadAbove = leadRate !== undefined && leadRate >= rate
  // Clear of the newest batch's points, which are on the right edge.
  const right = plot.width - 12
  const baseline = Math.round(y(rate)) + (isLeadAbove ? 17 : -9)
  return (
    <>
      <text
        x={right}
        y={baseline}
        textAnchor="end"
        // The outline is wide enough to close the gaps between letters and words, which
        // makes it a solid backing without measuring the text.
        className="fill-text stroke-surface stroke-[10px] font-mono [paint-order:stroke] [stroke-linejoin:round]"
      >
        {label}
      </text>
      {hasWarning && (
        <TriangleAlert
          x={right - label.length * LABEL_CHARACTER_WIDTH - WARNING_SIZE - 6}
          y={baseline - WARNING_SIZE + 2}
          size={WARNING_SIZE}
          className="fill-surface text-undecided"
        />
      )}
    </>
  )
}

function Lines({
  points,
  series,
  faint,
  focusedIndex,
}: {
  points: SeriesPoint[]
  series: ChartSeries[]
  /** The configs whose lines are context only: grey, thin and without points. */
  faint: string[]
  focusedIndex: number | null
}) {
  const { xCenter, y, plot, hoverIndex, seedOf } = useChart()
  const activeIndex = hoverIndex ?? focusedIndex
  const pathOf = line<KnownPoint>()
    .x(({ index }) => xCenter(index))
    .y(({ rate }) => y(rate))

  return (
    <g fill="none">
      {activeIndex !== null && (
        <line
          x1={xCenter(activeIndex)}
          x2={xCenter(activeIndex)}
          y1={0}
          y2={plot.height}
          className="stroke-text/40"
        />
      )}
      {series.map((entry) => {
        const { config, isDotted, shape } = entry
        const known = knownPoints(points, config)
        const isLeadLine = isLead(entry)
        const active = known.find(({ index }) => index === activeIndex)
        if (faint.includes(config)) {
          // A faint config with one batch has no line, and a lone grey dot says nothing.
          return (
            <path
              key={config}
              d={pathOf(known) ?? undefined}
              strokeWidth={1}
              className="stroke-muted/50"
            />
          )
        }
        const color = rgb(seedOf(config).fill)
        const role = isLeadLine ? "lead" : "other"
        return (
          <g key={config} stroke={color}>
            <path
              d={pathOf(known) ?? undefined}
              strokeWidth={isLeadLine ? 2.5 : 1.5}
              strokeDasharray={isDotted ? "2 5" : undefined}
            />
            {known.map(({ index, rate }) => (
              <ShapePath
                key={index}
                shape={shape}
                size={POINT_SIZE[role]}
                transform={`translate(${xCenter(index)},${y(rate)})`}
                fill={color}
                stroke="none"
              />
            ))}
            {active && (
              <ShapePath
                shape={shape}
                size={ACTIVE_POINT_SIZE[role]}
                transform={`translate(${xCenter(active.index)},${y(active.rate)})`}
                strokeWidth={2}
                className="fill-surface"
              />
            )}
          </g>
        )
      })}
    </g>
  )
}

function CrosshairTooltip({
  points,
  series,
  measure,
  isTile,
  focusedIndex,
}: {
  points: SeriesPoint[]
  series: ChartSeries[]
  measure: Measure
  /** A tile lists only the series it names. */
  isTile: boolean
  focusedIndex: number | null
}) {
  const { hoverIndex, xCenter, plot, margins, seedOf, ready } = useChart()
  const activeIndex = hoverIndex ?? focusedIndex
  if (activeIndex === null || !ready || !points[activeIndex]) return null
  const { startedAt, batchId, configs } = points[activeIndex]
  const isWarned = (config: string) => {
    const own = configs[config]
    return own !== undefined && hasTooFewBehind(own.trials, measure)
  }
  const listed = isTile ? series.slice(0, MOST_NAMED_LINES) : series

  return (
    <Readout
      x={margins.left + xCenter(activeIndex)}
      width={margins.left + plot.width + margins.right}
      vertical={{ top: margins.top }}
      className="grid-cols-[1fr_auto_auto]"
    >
      <span className="col-span-3 text-xs text-muted">
        {formatDay(startedAt)} · {batchLabel(batchId)}
      </span>
      {listed.map(({ config, shape, isDotted }) => {
        const own = configs[config]
        const color = rgb(seedOf(config).fill)
        return (
          <div key={config} className="contents">
            <span className="flex items-center gap-1.5" style={{ color }}>
              <SeriesSwatch shape={shape} isDotted={isDotted} color={color} />
              {config}
            </span>
            <span className="flex items-center justify-end gap-1.5">
              {isWarned(config) && (
                <TriangleAlert className="size-3 text-undecided" aria-hidden />
              )}
              {own ? measure.format(own.rate) : "–"}
            </span>
            <span className="text-right text-muted">{own?.trials ?? 0}</span>
          </div>
        )
      })}
      {listed.length < series.length && (
        <span className="col-span-3 text-xs text-muted">
          + {series.length - listed.length} more, expand for all
        </span>
      )}
      <span className="col-span-3 text-xs text-muted">
        {measure.name} · trials
      </span>
      {listed.some(({ config }) => isWarned(config)) && (
        <span className="col-span-3 mt-1 flex items-center gap-2 border-t border-line pt-2 text-xs">
          <TriangleAlert className="size-3 text-undecided" aria-hidden />
          too few graded trials to rely on
        </span>
      )}
    </Readout>
  )
}

CrosshairTooltip.chartLayer = "dom" as const

/** Only a pass rate rests on graded trials; a cost over two trials is what they cost. */
const hasTooFewBehind = (trials: number, measure: Measure) =>
  measure.isShare === true && isTooFewGraded(trials)

/** What the readout shows for one point, in words. */
function describePoint({ rate, trials }: KnownPoint, measure: Measure): string {
  const figures = `${measure.format(rate)} over ${trials} ${trials === 1 ? "trial" : "trials"}`
  if (!hasTooFewBehind(trials, measure)) return figures
  return `${figures}. Warning: ${trials} ${reasonText("few-trials")}`
}

const LARGEST_TARGET = 24

/**
 * dither-kit's own click selects a whole series, so each point gets a button over it.
 * They are HTML because the chart's SVG has role="img", which hides anything inside it
 * from a screen reader. Together they are one tab stop, and the arrow keys move between
 * them: left and right along a line, up and down through the series in legend order.
 */
function PointButtons({
  points,
  labels,
  series,
  measure,
  onPointClick,
  onFocusChange,
}: {
  points: SeriesPoint[]
  /** When each point's batch started. */
  labels: string[]
  series: ChartSeries[]
  measure: Measure
  onPointClick: (config: string, index: number) => void
  /** Called with null when focus leaves a point. */
  onFocusChange: (focused: PointPosition | null) => void
}) {
  const { xCenter, y, plot, margins, ready, setHoverIndex } = useChart()
  const buttons = useRef(new Map<string, HTMLButtonElement>())
  const [lastFocused, setLastFocused] = useState<PointPosition | null>(null)
  if (!ready) return null

  const configs = series.map(({ config }) => config)
  const tabStop = tabStopOf(points, series, lastFocused)
  const spacing = plot.width / Math.max(points.length - 1, 1)

  const moveFocus = (event: KeyboardEvent, from: PointPosition) => {
    if (!event.key.startsWith("Arrow")) return
    // With a modifier the key belongs to the browser: Alt and Left goes back.
    if (event.altKey || event.ctrlKey || event.metaKey) return
    // Otherwise the page scrolls as well.
    event.preventDefault()
    const next = pointAfterKey(points, configs, from, event.key)
    if (next) buttons.current.get(keyOf(next))?.focus()
  }

  // The lead's buttons come last, so they are on top where two points meet.
  return series.toReversed().flatMap(({ config }) =>
    knownPoints(points, config).map((point) => {
      const { index, rate } = point
      const position = { config, index }
      const key = keyOf(position)
      return (
        <button
          key={key}
          ref={(button) => {
            if (button) buttons.current.set(key, button)
            return () => void buttons.current.delete(key)
          }}
          type="button"
          title="Open these trials"
          aria-label={`Open the ${config} trials of ${labels[index]}: ${describePoint(point, measure)}`}
          tabIndex={tabStop && keyOf(tabStop) === key ? 0 : -1}
          onClick={() => onPointClick(config, index)}
          onKeyDown={(event) => moveFocus(event, position)}
          onFocus={() => {
            setLastFocused(position)
            onFocusChange(position)
            // Otherwise a resting pointer hides where the keyboard went.
            setHoverIndex(null)
          }}
          onBlur={() => onFocusChange(null)}
          className="absolute -translate-x-1/2 -translate-y-1/2 cursor-pointer rounded-full outline-ring focus-visible:outline-2"
          style={{
            left: margins.left + xCenter(index),
            top: margins.top + y(rate),
            width: Math.min(LARGEST_TARGET, spacing),
            height: LARGEST_TARGET,
          }}
        />
      )
    })
  )
}

const keyOf = ({ config, index }: PointPosition) => `${config} ${index}`

function isDrawn(
  points: SeriesPoint[],
  series: ChartSeries[],
  { config, index }: PointPosition
): boolean {
  return (
    series.some((entry) => entry.config === config) &&
    points[index]?.configs[config] !== undefined
  )
}

/** The last focused point while it is still drawn, else the newest point of a series. */
function tabStopOf(
  points: SeriesPoint[],
  series: ChartSeries[],
  lastFocused: PointPosition | null
): PointPosition | null {
  if (lastFocused && isDrawn(points, series, lastFocused)) return lastFocused
  for (const { config } of series) {
    const newest = nearestPoint(points, config, points.length - 1)
    if (newest) return newest
  }
  return null
}

PointButtons.chartLayer = "dom" as const
