import {
  createContext,
  type KeyboardEvent,
  type PointerEvent,
  use,
  useState,
} from "react"

import { Grid } from "@/components/dither-kit"
import { CartesianCanvas } from "@/components/dither-kit/cartesian-canvas"
import { CartesianRoot } from "@/components/dither-kit/cartesian-root"
import {
  type ChartConfig,
  ChartContext,
  useChart,
} from "@/components/dither-kit/chart-context"
import { rgb, usePalette } from "@/components/dither-kit/palette"
import { useChartDimensions } from "@/components/dither-kit/use-chart-dimensions"
import { XAxis } from "@/components/dither-kit/x-axis"
import { YAxis } from "@/components/dither-kit/y-axis"
import { groupBy } from "@/lib/data/groupBy"
import { cn } from "@/lib/utils"

import { formatPercent } from "../format"
import { type ChartSeries, Fill } from "./PassRateLine"
import {
  type FormData,
  PASS_RATE_FORMS,
  type PassRateForm,
} from "./passRateForms"
import { bridgeGaps, labelStep } from "./points"
import { Readout } from "./Readout"
import { SeriesSwatch, ShapePath } from "./SeriesShape"

/** Up to this many lines every one is named at its end. */
const MOST_ALL_NAMED = 6
const NAMED_OF_MANY = 5
const MOST_LISTED = 8
/** Geist Mono at 11px. */
const CHARACTER_WIDTH = 6.6
const LABEL_HEIGHT = 14
const TRIAL_STEPS = [1, 2, 5, 10, 20, 50, 100, 200, 500]
const TILT = -62
/** Areas, in px², of a point's shape and of the hovered or focused one. */
const POINT_SIZE = 44
const ACTIVE_POINT_SIZE = 130

type Active = { index: number; config: string }

type Band = { low: number; high: number }

type Label = {
  /** The lines that end at this figure. */
  ends: { config: string; index: number; value: number }[]
  text: string
  color: string
  top: number
}

/** What the canvas fills: the lead's range where there is one, else the area under it. */
const FillContext = createContext<{ lead?: string; band?: Band[] }>({})

const shorten = (text: string, most: number) =>
  text.length <= most ? text : `${text.slice(0, Math.max(most - 1, 1))}…`

const lastIndexOf = (values: (number | null)[]) =>
  values.findLastIndex((value) => value !== null)

/**
 * The pass rate card's lines on a dither-kit chart: one for each config, named at its end.
 * The lead has the kit's dithered fill. Arrow keys move a crosshair, and Enter does what a
 * click does.
 */
export function FormLines({
  data: { xLabels, lines },
  form,
  series,
  band,
  name,
  isLarge = false,
  onOpen,
}: {
  data: FormData
  form: PassRateForm
  /** The styles of the configs, the lead's in the accent. */
  series: ChartSeries[]
  /** A range behind the lead's line, one for each x place from the first. */
  band?: Band[]
  /** For screen readers. */
  name: string
  isLarge?: boolean
  onOpen?: (config: string, index: number) => void
}) {
  const { ref, size } = useChartDimensions<HTMLDivElement>()
  const palette = usePalette()
  const [active, setActive] = useState<Active | null>(null)

  const styleOf = (config: string) =>
    series.find((entry) => entry.config === config)!
  const colorOf = (config: string) => rgb(palette[styleOf(config).color].fill)
  const lead = series.find(({ color }) => color === "accent")?.config

  const byValue = lines
    .map(({ config, values }) => {
      const index = lastIndexOf(values)
      return { config, index, value: values[index]! }
    })
    .sort((a, b) => b.value - a.value || a.config.localeCompare(b.config))
  const named = new Set(
    (lines.length <= MOST_ALL_NAMED
      ? byValue
      : byValue.slice(0, NAMED_OF_MANY)
    ).map(({ config }) => config)
  )

  // Configs that end at the same figure share a label.
  const shared = [
    ...groupBy(
      byValue.filter(({ config }) => named.has(config)),
      ({ value }) => formatPercent(value)
    ),
  ].map(([rate, ends]) => {
    const configs = ends.map(({ config }) => config)
    const more = configs.length > 2 ? ` +${configs.length - 2}` : ""
    const own = lead && configs.includes(lead) ? lead : configs[0]
    return {
      ends,
      text: `${configs.slice(0, 2).join(", ")}${more} ${rate}`,
      color: colorOf(own),
    }
  })

  const isTilted = form === "tasks"
  const mostNameCharacters = isLarge ? 22 : 14
  const tickWidth =
    Math.max(0, ...xLabels.map(({ length }) => length)) * CHARACTER_WIDTH
  const nameWidth = Math.min(tickWidth, mostNameCharacters * CHARACTER_WIDTH)
  const labelColumn = Math.min(
    Math.max(0, ...shared.map(({ text }) => text.length)) * CHARACTER_WIDTH +
      28,
    size.width * 0.42
  )
  const margins = {
    top: 26,
    // A tilted name reaches left of its tick by about half its length.
    left: isTilted ? Math.max(40, nameWidth * 0.45) : 40,
    right: Math.max(labelColumn, 12),
    bottom: isTilted ? nameWidth * 0.89 + 34 : 38,
  }
  const plotWidth = Math.max(size.width - margins.left - margins.right, 0)
  const plotHeight = Math.max(size.height - margins.top - margins.bottom, 0)
  const count = xLabels.length
  const spacing = count > 1 ? plotWidth / (count - 1) : plotWidth
  // Where the kit's scales put a point, for the pointer and the readout.
  const x = (index: number) =>
    margins.left + (count > 1 ? index * spacing : plotWidth / 2)
  const y = (value: number) => margins.top + (1 - value) * plotHeight

  const tops = stack(
    shared.map(({ ends }) => y(ends[0].value)),
    margins.top,
    margins.top + plotHeight
  )
  const labels: Label[] = shared.map((label, i) => ({
    ...label,
    top: tops[i] - margins.top,
  }))

  const rows = Array.from(
    { length: count },
    (): Record<string, number | null> => ({})
  )
  for (const { config, values } of lines) {
    bridgeGaps(values).forEach((value, i) => (rows[i][config] = value))
  }
  const chartConfig: ChartConfig = Object.fromEntries(
    lines.map(({ config }) => [config, { color: styleOf(config).color }])
  )

  /** The lines with a point at this place, the highest first. */
  const at = (index: number) =>
    lines
      .flatMap(({ config, values }) => {
        const value = values[index]
        return value === null || value === undefined ? [] : { config, value }
      })
      .sort((a, b) => b.value - a.value)

  const listed = active ? at(active.index) : []
  const activeValue = listed.find(({ config }) => config === active?.config)
  const axis = PASS_RATE_FORMS.find(({ id }) => id === form)!.axis

  function point(event: PointerEvent<HTMLDivElement>) {
    const box = event.currentTarget.getBoundingClientRect()
    const index = Math.min(
      count - 1,
      Math.max(
        0,
        Math.round((event.clientX - box.left - x(0)) / Math.max(spacing, 1))
      )
    )
    const pointerY = event.clientY - box.top
    const [nearest] = at(index).sort(
      (a, b) =>
        Math.abs(y(a.value) - pointerY) - Math.abs(y(b.value) - pointerY)
    )
    setActive(nearest ? { index, config: nearest.config } : null)
  }

  function move(event: KeyboardEvent) {
    if (event.altKey || event.ctrlKey || event.metaKey) return
    if (event.key === "Enter" && active) {
      onOpen?.(active.config, active.index)
      return
    }
    const across = { ArrowLeft: -1, ArrowRight: 1 }[event.key]
    const down = { ArrowUp: -1, ArrowDown: 1 }[event.key]
    if (across === undefined && down === undefined) return
    event.preventDefault()
    const from = active ?? {
      index: count - 1,
      config: byValue[0]?.config ?? "",
    }
    const index = Math.min(count - 1, Math.max(0, from.index + (across ?? 0)))
    const here = at(index)
    if (here.length === 0) return
    const own = here.findIndex(({ config }) => config === from.config)
    const next =
      here[Math.min(here.length - 1, Math.max(0, own + (down ?? 0)))] ?? here[0]
    setActive({ index, config: next.config })
  }

  return (
    <div
      ref={ref}
      role="group"
      tabIndex={0}
      aria-label={`${name}. ${byValue.map(({ config, value }) => `${config} ${formatPercent(value)}`).join(", ")}`}
      onKeyDown={move}
      onBlur={() => setActive(null)}
      onPointerMove={point}
      onPointerLeave={() => setActive(null)}
      onClick={() => active && onOpen?.(active.config, active.index)}
      className={cn(
        "relative size-full min-h-0 rounded-sm outline-ring focus-visible:outline-2",
        onOpen && "cursor-pointer"
      )}
    >
      <FillContext value={{ lead, band }}>
        <CartesianRoot
          chartType="area"
          Canvas={FormFills}
          data={rows}
          config={chartConfig}
          yMax={1}
          animate={false}
          margins={margins}
        >
          <Grid strokeDasharray="none" />
          <YAxis tickFormatter={formatPercent} />
          {isTilted ? (
            <TiltedAxis labels={xLabels} mostCharacters={mostNameCharacters} />
          ) : (
            <XAxis
              maxTicks={Math.max(count, 1)}
              tickFormatter={(_, i) =>
                hasTick(form, i, count, plotWidth, tickWidth) ? xLabels[i] : ""
              }
            />
          )}
          <AxisTitles x={axis} />
          <Lines
            lines={lines}
            series={series}
            named={named}
            form={form}
            active={active}
          />
          <EndLabels labels={labels} />
        </CartesianRoot>
      </FillContext>
      {active && activeValue && (
        <Readout
          x={x(active.index)}
          width={size.width}
          vertical={{ top: margins.top }}
          className="grid-cols-[1fr_auto]"
        >
          <span className="col-span-2 text-xs text-muted">
            {form === "trials"
              ? `after ${xLabels[active.index]} ${active.index === 0 ? "trial" : "trials"}`
              : xLabels[active.index]}
          </span>
          {withActive(listed, active.config).map(({ config, value }) => (
            <div key={config} className="contents">
              <span
                className={cn(
                  "flex items-center gap-1.5",
                  config === active.config && "font-bold"
                )}
                style={{ color: colorOf(config) }}
              >
                <SeriesSwatch
                  shape={styleOf(config).shape}
                  isDotted={styleOf(config).isDotted}
                  color={colorOf(config)}
                />
                {config}
              </span>
              <span className="text-right">{formatPercent(value)}</span>
            </div>
          ))}
          {listed.length > MOST_LISTED && (
            <span className="col-span-2 text-xs text-muted">
              + {listed.length - MOST_LISTED} more
            </span>
          )}
        </Readout>
      )}
      <span role="status" className="sr-only">
        {active && activeValue
          ? `${active.config}: ${formatPercent(activeValue.value)}, ${axis} ${xLabels[active.index]}`
          : ""}
      </span>
    </div>
  )
}

/** The kit's own canvas, with its gradient fill. */
function FormFills() {
  const chart = useChart()
  const { lead, band } = use(FillContext)
  if (!lead || !chart.configKeys.includes(lead)) return null
  if (!band) return <Fill seriesKey={lead} configKeys={[lead]} />
  if (band.length === 0 || chart.dataLength < 2) return null
  // The band ends with the lead's last trial, and the canvas would fill on to the edge.
  const end = ((band.length - 1) / (chart.dataLength - 1)) * 100
  const ranges = chart.data.map((_, i): [number, number] => {
    const { low, high } = band[Math.min(i, band.length - 1)]
    return [low, high]
  })
  return (
    <div
      className="contents [&>canvas]:[mask-image:var(--band-mask)]"
      style={
        {
          "--band-mask": `linear-gradient(to right, black ${end}%, transparent ${end}%)`,
        } as object
      }
    >
      <ChartContext
        value={{
          ...chart,
          configKeys: [lead],
          bands: { [lead]: ranges },
          hoverIndex: null,
        }}
      >
        <CartesianCanvas />
      </ChartContext>
    </div>
  )
}

function hasTick(
  form: PassRateForm,
  index: number,
  count: number,
  plotWidth: number,
  tickWidth: number
) {
  if (form === "batch") {
    return index % labelStep(count, plotWidth, tickWidth) === 0
  }
  const spacing = plotWidth / Math.max(count - 1, 1)
  const step = TRIAL_STEPS.find((each) => each * spacing >= 32) ?? count
  return index === 0 || (index + 1) % step === 0
}

/** Task names on a slant, which the kit's axis has no setting for. */
function TiltedAxis({
  labels,
  mostCharacters,
}: {
  labels: string[]
  mostCharacters: number
}) {
  const { xCenter, plot } = useChart()
  const spacing = plot.width / Math.max(labels.length - 1, 1)
  const step = Math.ceil(14 / Math.max(spacing, 1))
  return (
    <g className="fill-muted font-mono text-[10px]">
      {labels.map((label, index) =>
        index % step === 0 ? (
          <text
            key={label}
            transform={`translate(${xCenter(index) + 3},${plot.height + 12}) rotate(${TILT})`}
            textAnchor="end"
          >
            <title>{label}</title>
            {shorten(label, mostCharacters)}
          </text>
        ) : null
      )}
    </g>
  )
}

function AxisTitles({ x }: { x: string }) {
  const { plot, margins } = useChart()
  return (
    <g className="fill-muted text-[11px]">
      <text x={6 - margins.left} y={12 - margins.top}>
        pass rate
      </text>
      <text
        x={plot.width}
        y={plot.height + margins.bottom - 4}
        textAnchor="end"
      >
        {x}
      </text>
    </g>
  )
}

function Lines({
  lines,
  series,
  named,
  form,
  active,
}: {
  lines: FormData["lines"]
  series: ChartSeries[]
  /** The configs drawn in their own colour and shape; the rest are faint. */
  named: ReadonlySet<string>
  form: PassRateForm
  active: Active | null
}) {
  const { xCenter, y, plot, seedOf } = useChart()
  const styles = new Map(series.map((entry) => [entry.config, entry]))
  const rank = (config: string) =>
    Number(styles.get(config)!.color === "accent") * 2 +
    Number(named.has(config))
  // The lead is drawn last, on top, and the unnamed first.
  const drawn = [...lines].sort((a, b) => rank(a.config) - rank(b.config))

  return (
    <g fill="none">
      {active && (
        <line
          x1={xCenter(active.index)}
          x2={xCenter(active.index)}
          y1={0}
          y2={plot.height}
          className="stroke-text/40"
        />
      )}
      {drawn.map(({ config, values }) => {
        const { color: tone, shape, isDotted } = styles.get(config)!
        const isLead = tone === "accent"
        const isActive = active?.config === config
        const isFaint = !named.has(config) && !isLead && !isActive
        const color = rgb(seedOf(config).fill)
        const end = lastIndexOf(values)
        const path = bridgeGaps(values)
          .flatMap((value, i) =>
            value === null ? [] : `${xCenter(i)},${y(value)}`
          )
          .join("L")
        return (
          <g
            key={config}
            stroke={isFaint ? undefined : color}
            className={isFaint ? "stroke-muted/40" : undefined}
          >
            <path
              d={`M${path}`}
              strokeWidth={isLead || isActive ? 2.5 : isFaint ? 1 : 1.5}
              strokeDasharray={isDotted && !isFaint ? "2 5" : undefined}
              strokeLinejoin="round"
            />
            {!isFaint &&
              values.map((value, i) =>
                // A batch can stand alone, with no line to it.
                value !== null && (form === "batch" || i === end) ? (
                  <ShapePath
                    key={i}
                    shape={shape}
                    size={POINT_SIZE}
                    transform={`translate(${xCenter(i)},${y(value)})`}
                    fill={color}
                    stroke="none"
                  />
                ) : null
              )}
            {isActive && values[active.index] != null && (
              <ShapePath
                shape={shape}
                size={ACTIVE_POINT_SIZE}
                transform={`translate(${xCenter(active.index)},${y(values[active.index]!)})`}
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

function EndLabels({ labels }: { labels: Label[] }) {
  const { xCenter, y, plot, margins } = useChart()
  const labelX = plot.width + 20
  const most = Math.floor((margins.right - 20) / CHARACTER_WIDTH)
  return (
    <g className="font-mono text-[11px]">
      {labels.map(({ ends, text, color, top }) => (
        <g key={text}>
          {ends.map(({ config, index, value }) => (
            <path
              key={config}
              d={`M${xCenter(index) + 7} ${y(value)}H${plot.width + 4}L${labelX - 4} ${top}`}
              fill="none"
              strokeDasharray="1 3"
              className="stroke-muted"
            />
          ))}
          <text x={labelX} y={top} dominantBaseline="central" fill={color}>
            <title>{text}</title>
            {shorten(text, most)}
          </text>
        </g>
      ))}
    </g>
  )
}

/** The first few, with the pointed one in place of the last when it is further down. */
function withActive<Entry extends { config: string }>(
  listed: Entry[],
  config: string
): Entry[] {
  const first = listed.slice(0, MOST_LISTED)
  if (first.some((entry) => entry.config === config)) return first
  return [
    ...first.slice(0, -1),
    ...listed.filter((entry) => entry.config === config),
  ]
}

/** Label centres near those wanted, none closer than a line, within top and bottom. */
function stack(wanted: number[], top: number, bottom: number): number[] {
  const placed: number[] = []
  for (const at of wanted) {
    const lowest = placed.length ? placed.at(-1)! + LABEL_HEIGHT : top
    placed.push(Math.max(at, lowest))
  }
  for (let i = placed.length - 1; i >= 0; i--) {
    const highest =
      i === placed.length - 1 ? bottom : placed[i + 1] - LABEL_HEIGHT
    placed[i] = Math.min(placed[i], highest)
  }
  return placed
}
