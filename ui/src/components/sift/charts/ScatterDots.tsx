import { scaleLinear } from "d3-scale"
import { TriangleAlert } from "lucide-react"
import { useState } from "react"

import { rgb, usePalette } from "@/components/dither-kit/palette"
import { useChartDimensions } from "@/components/dither-kit/use-chart-dimensions"
import { ConfigLogo } from "@/components/sift/ModelName"
import type { TrialListItem } from "@/lib/api"
import type { TrustWarning } from "@/lib/data/trust"
import { cn } from "@/lib/utils"

import { reasonText } from "../reasonText"
import { type DotGroup, groupAfterKey, groupDots } from "./groupDots"
import { type Measure, PASS_RATE } from "./measure"
import type { ChartSeries } from "./PassRateLine"
import { placeLabels } from "./placeLabels"
import { Readout } from "./Readout"
import { useMarkNavigation } from "./useMarkNavigation"

export type ScatterDot = Pick<ChartSeries, "config" | "color"> & {
  /** In the units of `xMeasure`; for a cost, dollars. */
  x: number
  /** In the units of `yMeasure`. */
  y: number
  /** Leave out where a measure is the trial count already, or it is given twice. */
  trials?: number
  /** The trials behind a pass rate, where a trial count beside it says another number. */
  graded?: number
  /** Why the figures may not hold, as `rateWarning` gives it. */
  warning?: TrustWarning | null
}

// Room for the largest dot at the edges of the plot.
const INSET = 10
/** Between an end value and the y axis. */
const END_GAP = 6
// Geist Mono's advance is 0.6em, and the labels are 12px.
const LABEL_CHARACTER_WIDTH = 7.2
const TARGET_SIZE = 24
const WARNING_SIZE = 12
/** In a readout that lists the items at one place. */
const ITEMS_PER_COLUMN = 8
/** A long name then does not make a readout wider than its chart. */
const WRAPPING_NAME = "whitespace-normal wrap-anywhere"

/**
 * Two measures against each other, one dot per config. dither-kit has no scatter chart. Dots
 * at the same place are drawn as one with their number beside it, and its readout lists them.
 */
export function ScatterDots({
  dots,
  trials,
  itemsName = "configs",
  xMeasure,
  yMeasure = PASS_RATE,
  hasAxes = false,
  onDotClick,
}: {
  dots: ScatterDot[]
  /** Those the dots count, for the mark before a config's name. */
  trials?: readonly TrialListItem[]
  /** What the dots stand for, for the number beside a shared one: "tasks" gives "3 tasks". */
  itemsName?: string
  xMeasure: Measure
  yMeasure?: Measure
  hasAxes?: boolean
  /** `key` is the dot's `config`. A dot that stands for several opens nothing. */
  onDotClick?: (key: string) => void
}) {
  const { ref, size } = useChartDimensions<HTMLDivElement>()
  const palette = usePalette()
  // Apart, so that the pointer leaving a dot keeps the readout of one still in focus.
  const [hoveredId, setHoveredId] = useState<string | null>(null)
  const [focusedId, setFocusedId] = useState<string | null>(null)

  const groups = groupDots(dots)
  const { tabIndexOf, navigationProps } = useMarkNavigation(
    groups.map(({ id }) => id),
    (id, key) => groupAfterKey(groups, id, key)
  )

  const xDomain = domainOf(
    xMeasure,
    dots.map((dot) => dot.x)
  )
  const yDomain = domainOf(
    yMeasure,
    dots.map((dot) => dot.y)
  )
  // Without axes, the left margin holds the y axis's two end values and its name between.
  const yEndWidth =
    Math.max(...yDomain.map((end) => yMeasure.format(end).length)) *
    LABEL_CHARACTER_WIDTH
  const margins = hasAxes
    ? { top: 28, right: 24, bottom: 48, left: 56 }
    : { top: 0, right: 0, bottom: 18, left: Math.ceil(yEndWidth) + END_GAP }
  const axisX = margins.left
  const plotRight = size.width - margins.right
  const axisY = Math.max(size.height - margins.bottom, margins.top)
  const xScale = scaleLinear(xDomain, [axisX + INSET, plotRight - INSET])
  const yScale = scaleLinear(yDomain, [axisY - INSET, margins.top + INSET])
  // A narrow plot has no room for six figures such as "$0.050" side by side.
  const xTickCount = Math.max(
    2,
    Math.min(6, Math.floor((plotRight - axisX) / 64))
  )
  const nameOf = (group: DotGroup) =>
    group.dots.length === 1 ? group.id : `${group.dots.length} ${itemsName}`
  const labels = placeLabels(
    groups.map((group) => ({
      x: xScale(group.x),
      y: yScale(group.y),
      labelWidth: nameOf(group).length * LABEL_CHARACTER_WIDTH,
    })),
    { left: axisX, right: plotRight, top: margins.top, bottom: axisY }
  )
  const active =
    groups.find(({ id }) => id === hoveredId) ??
    groups.find(({ id }) => id === focusedId)

  return (
    <div
      ref={ref}
      role="group"
      aria-label={`${yMeasure.name} against ${xMeasure.name}`}
      className="relative size-full min-h-0"
      {...navigationProps}
    >
      <svg
        width={size.width}
        height={size.height}
        aria-hidden
        // A warning mark on a dot at 100% reaches past the top edge.
        className="absolute inset-0 overflow-visible fill-muted font-mono text-xs"
      >
        {hasAxes && (
          <>
            {yScale.ticks(5).map((tick) => (
              <g key={tick} transform={`translate(0,${yScale(tick)})`}>
                <path d={`M${axisX} 0H${plotRight}`} className="stroke-line" />
                <text x={axisX - 8} textAnchor="end" dominantBaseline="central">
                  {yMeasure.format(tick)}
                </text>
              </g>
            ))}
            {xScale.ticks(xTickCount).map((tick) => (
              <text
                key={tick}
                x={xScale(tick)}
                y={axisY + 18}
                textAnchor="middle"
              >
                {xMeasure.format(tick)}
              </text>
            ))}
            <text x={axisX} y={12}>
              {yMeasure.name}
            </text>
            <text x={plotRight} y={size.height - 4} textAnchor="end">
              {xMeasure.name}
            </text>
          </>
        )}
        {!hasAxes && (
          <>
            {yDomain.map((end) => (
              <text
                key={end}
                x={axisX - END_GAP}
                y={yScale(end)}
                textAnchor="end"
                dominantBaseline="central"
              >
                {yMeasure.format(end)}
              </text>
            ))}
            <text
              transform={`translate(${(axisX - END_GAP) / 2},${axisY / 2}) rotate(-90)`}
              textAnchor="middle"
              dominantBaseline="central"
            >
              {yMeasure.name}
            </text>
            {xDomain.map((end, i) => (
              <text
                key={end}
                x={i === 0 ? axisX : plotRight}
                y={size.height - 2}
                textAnchor={i === 0 ? "start" : "end"}
              >
                {xMeasure.format(end)}
              </text>
            ))}
            <text
              x={(axisX + plotRight) / 2}
              y={size.height - 2}
              textAnchor="middle"
            >
              {xMeasure.name}
            </text>
          </>
        )}
        <path
          d={`M${axisX - 0.5} ${margins.top}V${axisY + 0.5}H${plotRight}`}
          fill="none"
          className="stroke-line"
        />
        {groups.map(({ id, color, x, y }) => (
          <circle
            key={id}
            cx={xScale(x)}
            cy={yScale(y)}
            r={color === "accent" ? 9 : 7}
            fill={rgb(palette[color].fill)}
          />
        ))}
        {/* After every dot, so that none hides a warning. */}
        {groups.map(
          ({ id, x, y, dots: own }) =>
            own.some(({ warning }) => warning) && (
              <TriangleAlert
                key={id}
                x={xScale(x)}
                y={yScale(y) - WARNING_SIZE}
                size={WARNING_SIZE}
                className="fill-surface text-undecided"
              />
            )
        )}
        {groups.map((group, i) => {
          const label = labels[i]
          if (!label) return null
          return (
            <text
              key={group.id}
              x={label.x}
              y={label.y}
              textAnchor={label.isLeftOfDot ? "end" : "start"}
              dominantBaseline="central"
              // In a tight cluster a label can be nearer to another config's dot.
              fill={rgb(palette[group.color].fill)}
            >
              {shortenTo(label.width, nameOf(group))}
            </text>
          )
        })}
      </svg>
      {groups.map((group) => {
        const { id, x, y } = group
        const description = describe(group, xMeasure, yMeasure)
        const target = {
          tabIndex: tabIndexOf(id),
          // Move and not enter, so that a pointer already on the dot can take over again.
          onPointerMove: () => setHoveredId(id),
          onPointerLeave: () => setHoveredId(null),
          onFocus: () => {
            setFocusedId(id)
            // Otherwise a resting pointer hides where the keyboard went.
            setHoveredId(null)
          },
          onBlur: () => setFocusedId(null),
          className:
            "absolute -translate-x-1/2 -translate-y-1/2 rounded-full outline-ring focus-visible:outline-2",
          style: {
            left: xScale(x),
            top: yScale(y),
            width: TARGET_SIZE,
            height: TARGET_SIZE,
          },
        }
        const canOpen = onDotClick && group.dots.length === 1
        return (
          <div key={id} data-mark-id={id}>
            {canOpen ? (
              <button
                type="button"
                title={`Open the ${id} trials`}
                aria-label={`Open the ${id} trials: ${description}`}
                onClick={() => onDotClick(id)}
                {...target}
                className={cn(target.className, "cursor-pointer")}
              />
            ) : (
              <span
                role="img"
                aria-label={`${nameOf(group)}: ${description}`}
                {...target}
              />
            )}
          </div>
        )
      })}
      {active && (
        <Readout
          x={xScale(active.x)}
          width={size.width}
          // Clear of the dot's label, which is on the same side.
          vertical={
            yScale(active.y) > size.height / 2
              ? { bottom: size.height - yScale(active.y) + TARGET_SIZE / 2 }
              : { top: yScale(active.y) + TARGET_SIZE / 2 }
          }
          staysInChart
          // Not 1fr: the config's name spans both columns, and a span over a flexible one
          // does not widen the panel.
          className="grid-cols-[auto_auto]"
        >
          <span
            className={cn("col-span-2", WRAPPING_NAME)}
            style={{ color: rgb(palette[active.color].fill) }}
          >
            <ConfigLogo
              config={nameOf(active)}
              trials={trials}
              className="mr-2 inline-block align-middle"
            />
            {nameOf(active)}
          </span>
          <span className="text-muted">{yMeasure.name}</span>
          <span className="text-right">{yMeasure.format(active.y)}</span>
          <span className="text-muted">{xMeasure.name}</span>
          <span className="text-right">{xMeasure.format(active.x)}</span>
          {active.dots.length === 1 ? (
            <OwnDetails dot={active.dots[0]} />
          ) : (
            <SharedDetails
              dots={active.dots}
              ownTrials={trials}
              listsAll={hasAxes}
            />
          )}
        </Readout>
      )}
    </div>
  )
}

function OwnDetails({ dot: { trials, graded, warning } }: { dot: ScatterDot }) {
  return (
    <>
      {graded !== undefined && (
        <>
          <span className="text-muted">graded</span>
          <span className="text-right">{graded}</span>
        </>
      )}
      {trials !== undefined && (
        <>
          <span className="text-muted">trials</span>
          <span className="text-right">{trials}</span>
        </>
      )}
      {warning && (
        <Caution
          warning={warning}
          className="col-span-2 mt-1 border-t border-line pt-2"
        />
      )}
    </>
  )
}

/** Each of the dots at one place, with what the figures above the list do not say. */
function SharedDetails({
  dots,
  ownTrials,
  listsAll,
}: {
  dots: ScatterDot[]
  ownTrials?: readonly TrialListItem[]
  /** False in a tile, which has room for one column. */
  listsAll: boolean
}) {
  const palette = usePalette()
  const listed = listsAll ? dots : dots.slice(0, ITEMS_PER_COLUMN)
  const columns = Math.ceil(listed.length / ITEMS_PER_COLUMN)
  const unlisted = dots.length - listed.length
  return (
    <ul
      className="col-span-2 mt-1 grid gap-x-6 gap-y-1.5 border-t border-line pt-2"
      style={{ gridTemplateColumns: `repeat(${columns}, auto)` }}
    >
      {listed.map(({ config, color, trials, graded, warning }) => (
        <li key={config}>
          <span className="flex justify-between gap-4">
            <span
              className={WRAPPING_NAME}
              style={{ color: rgb(palette[color].fill) }}
            >
              <ConfigLogo
                config={config}
                trials={ownTrials}
                className="mr-2 inline-block align-middle"
              />
              {config}
            </span>
            <span className="text-muted">
              {trials !== undefined && trialCount(trials)}
              {graded !== undefined && `${graded} graded`}
            </span>
          </span>
          {warning && <Caution warning={warning} />}
        </li>
      ))}
      {unlisted > 0 && (
        <li className="text-xs whitespace-normal text-muted">
          and {unlisted} more, expand to see all
        </li>
      )}
    </ul>
  )
}

/** Has no width of its own, so that a long reason wraps and does not widen the panel. */
function Caution({
  warning,
  className,
}: {
  warning: TrustWarning
  className?: string
}) {
  return (
    <span
      className={cn(
        "flex w-0 min-w-full gap-2 text-xs whitespace-normal",
        className
      )}
    >
      <TriangleAlert
        className="mt-0.5 size-3 shrink-0 text-undecided"
        aria-hidden
      />
      {reasonsIn(warning)}
    </span>
  )
}

const trialCount = (trials: number) =>
  `${trials} ${trials === 1 ? "trial" : "trials"}`

const reasonsIn = ({ reasons }: TrustWarning) =>
  reasons
    .map(({ reason, count }) => `${count} ${reasonText(reason)}`)
    .join("; ")

/** What the readout shows under the name, in words. */
function describe(
  { x, y, dots }: DotGroup,
  xMeasure: Measure,
  yMeasure: Measure
): string {
  const figures = `${yMeasure.name} ${yMeasure.format(y)}, ${xMeasure.name} ${xMeasure.format(x)}`
  const detailsOf = ({ trials, graded, warning }: ScatterDot) =>
    (trials === undefined ? "" : `, ${trialCount(trials)}`) +
    (graded === undefined ? "" : `, ${graded} graded`) +
    (warning ? `, warning: ${reasonsIn(warning)}` : "")
  if (dots.length === 1) return figures + detailsOf(dots[0])
  // A sentence for each item, since commas and semicolons separate the reasons of a warning.
  const items = dots.map((dot) => dot.config + detailsOf(dot))
  return [figures, ...items].join(". ")
}

/** SVG text has no ellipsis of its own. */
function shortenTo(width: number, label: string): string {
  // Rounded, since subtracting pixel positions can leave a label a hair short of its width.
  const room = Math.floor(width / LABEL_CHARACTER_WIDTH + 0.01)
  if (label.length <= room) return label
  return `${label.slice(0, Math.max(room - 1, 0))}…`
}

/** Zero to one for a share, else zero to a round number above the largest value. */
function domainOf(measure: Measure, values: number[]): number[] {
  if (measure.isShare) return [0, 1]
  const largest = Math.max(0, ...values) || 1
  return scaleLinear([0, largest], [0, 1]).nice().domain()
}
