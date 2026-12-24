import { line } from "d3-shape"
import { useMemo } from "react"

import {
  Area,
  type DitherColor,
  Grid,
  ReferenceLine,
} from "@/components/dither-kit"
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

import { batchLabel, formatDay, formatPercent } from "../format"
import { bridgeGaps } from "./points"

/** One config's line. `accent` marks the lead config, which also gets the dithered fill. */
export type ChartSeries = {
  /** The config slug, a key of `SeriesPoint.configs`. */
  config: string
  color: Exclude<DitherColor, "pass" | "fail" | "undecided">
  isDotted?: boolean
}

export type ReferenceRate = { rate: number; label: string }

type Row = Record<string, number | null>

// A series only to dither-kit, so its y axis reaches the reference line. The space keeps
// it apart from every config slug.
const REFERENCE_KEY = "reference rate"

const isLead = ({ color }: { color: DitherColor }) => color === "accent"

/** Pass rate for each batch, one line per config. Expects points oldest first. */
export function PassRateLine({
  points,
  series,
  hasAxes = false,
  reference,
  onPointClick,
}: {
  points: SeriesPoint[]
  series: ChartSeries[]
  hasAxes?: boolean
  reference?: ReferenceRate
  /** `index` is the point's position in `points`. */
  onPointClick?: (config: string, index: number) => void
}) {
  const rows = useMemo(
    () => toRows(points, series, reference?.rate),
    [points, series, reference?.rate]
  )
  const chartConfig = useMemo(() => {
    const entries: ChartConfig = {}
    for (const { config, color } of series) entries[config] = { color }
    if (reference) entries[REFERENCE_KEY] = { color: "grey" }
    return entries
  }, [series, reference])
  const leadLast = series.toSorted(
    (a, b) => Number(isLead(a)) - Number(isLead(b))
  )
  const lead = series.find(isLead)

  return (
    <div
      role="group"
      aria-label="Pass rate by batch"
      // dither-kit's axis text is 10px, below the smallest size in the design.
      className="size-full min-h-0 [&_svg_text]:text-xs"
    >
      <CartesianRoot
        chartType="area"
        Canvas={LeadFill}
        data={rows}
        config={chartConfig}
        animate={false}
        margins={
          hasAxes
            ? { top: 8, right: 24, bottom: 28, left: 48 }
            : { top: 8, right: 4, bottom: 4, left: 4 }
        }
      >
        <Grid strokeDasharray="none" />
        {lead && <Area dataKey={lead.config} variant="dotted" />}
        {hasAxes && <YAxis tickFormatter={formatPercent} />}
        {hasAxes && (
          <XAxis tickFormatter={(_, i) => formatDay(points[i].startedAt)} />
        )}
        {reference && (
          <ReferenceLine
            y={reference.rate}
            label={reference.label}
            strokeDasharray="6 6"
          />
        )}
        <Lines points={points} series={leadLast} hasDots={hasAxes} />
        <CrosshairTooltip points={points} series={series} />
        {onPointClick && (
          <PointButtons
            points={points}
            series={leadLast}
            onPointClick={onPointClick}
          />
        )}
      </CartesianRoot>
    </div>
  )
}

function toRows(
  points: SeriesPoint[],
  series: ChartSeries[],
  referenceRate: number | undefined
): Row[] {
  const rows = points.map((): Row =>
    referenceRate === undefined ? {} : { [REFERENCE_KEY]: referenceRate }
  )
  for (const { config } of series) {
    const rates = points.map((point) => point.configs[config]?.rate ?? null)
    bridgeGaps(rates).forEach((rate, i) => (rows[i][config] = rate))
  }
  return rows
}

/**
 * dither-kit's canvas, limited to the lead series. The canvas paints every series it is
 * given and reads a missing value as zero, so the others are drawn as SVG lines and the
 * fill is cut where the lead has no batch yet or none any more.
 */
function LeadFill() {
  const chart = useChart()
  const { config, configKeys, data } = chart
  const leadKeys = useMemo(
    () =>
      configKeys.filter(
        (key) => isLead(config[key]) && data.some((row) => row[key] !== null)
      ),
    [config, configKeys, data]
  )
  const isKnown = data.map((row) => leadKeys.some((key) => row[key] !== null))
  const lastIndex = Math.max(data.length - 1, 1)
  const cutLeft = (isKnown.indexOf(true) / lastIndex) * 100
  const cutRight = (1 - isKnown.lastIndexOf(true) / lastIndex) * 100

  if (leadKeys.length === 0) return null
  return (
    <div
      // dither-kit fills solid at the floor; the mask fades it out there instead, so the
      // grid and the lines below the lead stay readable.
      className="contents [&>canvas]:mask-b-from-0% [&>canvas]:[clip-path:var(--fill-clip)]"
      style={{ "--fill-clip": `inset(0 ${cutRight}% 0 ${cutLeft}%)` } as object}
    >
      <ChartContext
        // Without a hover index the canvas leaves the crosshair to <Lines>.
        value={{ ...chart, configKeys: leadKeys, hoverIndex: null }}
      >
        <CartesianCanvas />
      </ChartContext>
    </div>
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

function Lines({
  points,
  series,
  hasDots,
}: {
  points: SeriesPoint[]
  series: ChartSeries[]
  hasDots: boolean
}) {
  const { xCenter, y, plot, hoverIndex, seedOf } = useChart()
  const pathOf = line<KnownPoint>()
    .x(({ index }) => xCenter(index))
    .y(({ rate }) => y(rate))

  return (
    <g fill="none">
      {hoverIndex !== null && (
        <line
          x1={xCenter(hoverIndex)}
          x2={xCenter(hoverIndex)}
          y1={0}
          y2={plot.height}
          className="stroke-text/40"
        />
      )}
      {series.map((entry) => {
        const { config, isDotted } = entry
        const known = knownPoints(points, config)
        const color = rgb(seedOf(config).fill)
        const isLeadLine = isLead(entry)
        const hovered = known.find(({ index }) => index === hoverIndex)
        return (
          <g key={config} stroke={color}>
            <path
              d={pathOf(known) ?? undefined}
              strokeWidth={isLeadLine ? 2.5 : 1.5}
              strokeDasharray={isDotted ? "2 5" : undefined}
            />
            {/* A single batch gives a path with no length, so it needs its dot. */}
            {(hasDots || known.length === 1) &&
              known.map(({ index, rate }) => (
                <circle
                  key={index}
                  cx={xCenter(index)}
                  cy={y(rate)}
                  r={isLeadLine ? 3.5 : 2.5}
                  fill={color}
                  stroke="none"
                />
              ))}
            {hovered && (
              <circle
                cx={xCenter(hovered.index)}
                cy={y(hovered.rate)}
                r={isLeadLine ? 6 : 5}
                strokeWidth={isLeadLine ? 2.5 : 2}
                className="fill-surface"
              />
            )}
          </g>
        )
      })}
    </g>
  )
}

const TOOLTIP_GAP = 16

function CrosshairTooltip({
  points,
  series,
}: {
  points: SeriesPoint[]
  series: ChartSeries[]
}) {
  const { hoverIndex, xCenter, plot, margins, seedOf, ready } = useChart()
  if (hoverIndex === null || !ready || !points[hoverIndex]) return null
  const { startedAt, batchId, configs } = points[hoverIndex]
  const x = xCenter(hoverIndex)
  const isRightHalf = x > plot.width / 2

  return (
    <div
      className="pointer-events-none absolute z-10 grid grid-cols-[1fr_auto_auto] gap-x-4 gap-y-1 rounded-sm border border-line bg-raised px-4 py-3 font-mono text-sm whitespace-nowrap"
      style={{
        top: margins.top,
        ...(isRightHalf
          ? { right: margins.right + plot.width - x + TOOLTIP_GAP }
          : { left: margins.left + x + TOOLTIP_GAP }),
      }}
    >
      <span className="col-span-3 text-xs text-muted">
        {formatDay(startedAt)} · {batchLabel(batchId)}
      </span>
      {series.map(({ config }) => {
        const own = configs[config]
        return (
          <div key={config} className="contents">
            <span style={{ color: rgb(seedOf(config).fill) }}>{config}</span>
            <span className="text-right">
              {own ? formatPercent(own.rate) : "–"}
            </span>
            <span className="text-right text-muted">{own?.trials ?? 0}</span>
          </div>
        )
      })}
      <span className="col-span-3 text-xs text-muted">pass rate · trials</span>
    </div>
  )
}

CrosshairTooltip.chartLayer = "dom" as const

const LARGEST_TARGET = 24

/**
 * dither-kit's own click selects a whole series, so each point gets a button over it.
 * They are HTML because the chart's SVG has role="img", which hides anything inside it
 * from a screen reader.
 */
function PointButtons({
  points,
  series,
  onPointClick,
}: {
  points: SeriesPoint[]
  series: ChartSeries[]
  onPointClick: (config: string, index: number) => void
}) {
  const { xCenter, y, plot, margins, ready, setHoverIndex } = useChart()
  if (!ready) return null
  const spacing = plot.width / Math.max(points.length - 1, 1)

  return series.flatMap(({ config }) =>
    knownPoints(points, config).map(({ index, rate, trials }) => (
      <button
        key={`${config} ${index}`}
        type="button"
        title="Open these trials"
        aria-label={`Open the ${config} trials of ${formatDay(points[index].startedAt)}: ${formatPercent(rate)} over ${trials} trials`}
        onClick={() => onPointClick(config, index)}
        onFocus={() => setHoverIndex(index)}
        onBlur={() => setHoverIndex(null)}
        className="absolute -translate-x-1/2 -translate-y-1/2 cursor-pointer rounded-full outline-ring focus-visible:outline-2"
        style={{
          left: margins.left + xCenter(index),
          top: margins.top + y(rate),
          width: Math.min(LARGEST_TARGET, spacing),
          height: LARGEST_TARGET,
        }}
      />
    ))
  )
}

PointButtons.chartLayer = "dom" as const
