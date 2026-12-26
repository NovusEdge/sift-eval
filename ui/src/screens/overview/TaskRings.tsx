import { type PointerEvent, useState } from "react"

import { polarX, polarY } from "@/components/dither-kit/polar"
import { useChartDimensions } from "@/components/dither-kit/use-chart-dimensions"
import type { RadarSpoke, Tally } from "@/components/sift/charts/radarData"
import { Readout } from "@/components/sift/charts/Readout"
import { useMarkNavigation } from "@/components/sift/charts/useMarkNavigation"
import { formatPercent } from "@/components/sift/format"
import { cn } from "@/lib/utils"

import { nearestSpoke, ringRadius, RINGS, spokeAngle } from "./taskShares"

/** Room beside the circle for task names, which are cut off with an ellipsis. */
const MARGINS = { x: 72, y: 18 }
/** Without names, room for a dot on the outer ring. */
const BARE_MARGIN = 6
const LABEL_GAP = 10
/** With `namesWhenRoom`, a circle smaller than this is worth more than the names. */
const SMALLEST_NAMED_RADIUS = 88
const DOT_RADIUS = 3

const COLORS = {
  accent: { dot: "fill-accent", line: "stroke-accent", text: "text-accent" },
  text: { dot: "fill-text", line: "stroke-text", text: "text-text" },
}

const passedDetail = ({ passed, graded }: Tally) =>
  `${passed} of ${graded} passed`

/**
 * A dot per task on three rings: never, sometimes and always passed. Each spoke's first
 * tally is drawn. A task with nothing graded has a dashed dot on the outer ring.
 */
export function TaskRings({
  spokes,
  label,
  color,
  isShareOfConfigs = false,
  hasRingLabels = false,
  namesWhenRoom = false,
  detailOf = passedDetail,
  openHint = "Open its trials",
  onTaskOpen,
}: {
  spokes: RadarSpoke[]
  /** Whose figures these are, for the readout and screen readers. */
  label: string
  color: keyof typeof COLORS
  /** The tallies count configs, so a dot can lie between two rings. */
  isShareOfConfigs?: boolean
  hasRingLabels?: boolean
  /** Draws the names only where the box has room, and otherwise the circle alone. */
  namesWhenRoom?: boolean
  detailOf?: (tally: Tally) => string
  openHint?: string
  onTaskOpen: (task: string) => void
}) {
  const { ref, size } = useChartDimensions<HTMLDivElement>()
  const [activeIndex, setActiveIndex] = useState<number | null>(null)
  const tasks = spokes.map(({ task }) => task)
  const { tabIndexOf, navigationProps } = useMarkNavigation(
    tasks,
    (task, key) => {
      const step = {
        ArrowRight: 1,
        ArrowDown: 1,
        ArrowLeft: -1,
        ArrowUp: -1,
      }[key]
      if (!step) return null
      return tasks[(tasks.indexOf(task) + step + tasks.length) % tasks.length]
    }
  )

  const { width, height } = size
  const namedRadius = Math.min(width / 2 - MARGINS.x, height / 2 - MARGINS.y)
  const isBare = namesWhenRoom && namedRadius < SMALLEST_NAMED_RADIUS
  const radius = isBare
    ? Math.min(width, height) / 2 - BARE_MARGIN
    : namedRadius
  const center = { x: width / 2, y: height / 2 }
  const pointAt = (distance: number, angle: number) => ({
    x: polarX(center.x, distance, angle),
    y: polarY(center.y, distance, angle),
  })

  const dots = spokes.map(({ tallies }, index) => {
    const { passed, graded } = tallies[0]
    const reach =
      graded > 0 ? ringRadius(passed / graded, isShareOfConfigs) : RINGS.always
    return {
      ...pointAt(reach * radius, spokeAngle(index, spokes.length)),
      isRun: graded > 0,
      isNever: graded > 0 && passed === 0,
    }
  })

  const active = activeIndex === null ? undefined : spokes[activeIndex]
  const tip = activeIndex === null ? undefined : dots[activeIndex]

  function pointTo(event: PointerEvent<SVGCircleElement>) {
    const box = event.currentTarget.getBoundingClientRect()
    setActiveIndex(
      nearestSpoke(
        event.clientX - box.left - box.width / 2,
        event.clientY - box.top - box.height / 2,
        spokes.length
      )
    )
  }

  return (
    <div ref={ref} className="relative size-full min-h-0">
      {radius > 0 && (
        <>
          <svg
            aria-hidden
            width={width}
            height={height}
            className="absolute inset-0"
          >
            {Object.values(RINGS).map((ring) => (
              <circle
                key={ring}
                cx={center.x}
                cy={center.y}
                r={ring * radius}
                className="fill-none stroke-line"
              />
            ))}
            {spokes.map(({ task }, index) => {
              const angle = spokeAngle(index, spokes.length)
              const end = pointAt(radius, angle)
              return (
                <line
                  key={task}
                  x1={center.x}
                  y1={center.y}
                  x2={end.x}
                  y2={end.y}
                  className="stroke-line"
                />
              )
            })}
            {/* Only neighbours that both ran are joined: a line over a not-run spoke cuts
                across the centre and reads as a pass rate there. */}
            {dots.map((dot, index) => {
              const next = dots[(index + 1) % dots.length]
              if (dots.length < 2 || !dot.isRun || !next.isRun) return null
              return (
                <line
                  key={index}
                  x1={dot.x}
                  y1={dot.y}
                  x2={next.x}
                  y2={next.y}
                  className={cn("opacity-60", COLORS[color].line)}
                />
              )
            })}
            {hasRingLabels &&
              Object.entries(RINGS).map(([name, ring]) => {
                // Halfway between the hardest task and the easiest, clear of their dots.
                const angle = spokeAngle(-0.5, spokes.length)
                const at = pointAt(ring * radius, angle)
                return (
                  <text
                    key={name}
                    x={at.x}
                    y={at.y}
                    textAnchor="middle"
                    dominantBaseline="central"
                    strokeWidth={3}
                    paintOrder="stroke"
                    className="fill-muted stroke-surface text-[9px]"
                  >
                    {name}
                  </text>
                )
              })}
            {dots.map(({ x, y, isRun, isNever }, index) => (
              <circle
                key={spokes[index].task}
                cx={x}
                cy={y}
                r={activeIndex === index ? DOT_RADIUS + 1 : DOT_RADIUS}
                strokeDasharray={isRun ? undefined : "2 2"}
                className={
                  !isRun
                    ? "fill-surface stroke-muted"
                    : isNever
                      ? "fill-fail"
                      : COLORS[color].dot
                }
              />
            ))}
            {/* For the pointer, which picks the nearest spoke; the names are for the keyboard. */}
            <circle
              cx={center.x}
              cy={center.y}
              r={radius + DOT_RADIUS}
              fill="transparent"
              className="cursor-pointer"
              onPointerMove={pointTo}
              onPointerLeave={() => setActiveIndex(null)}
              onClick={() => active && onTaskOpen(active.task)}
            />
          </svg>
          <div {...navigationProps}>
            {spokes.map(({ task, tallies }, index) => {
              const angle = spokeAngle(index, spokes.length)
              const { x, y } = pointAt(radius + LABEL_GAP, angle)
              const side =
                Math.abs(Math.cos(angle)) < 0.3
                  ? "middle"
                  : Math.cos(angle) > 0
                    ? "right"
                    : "left"
              const place = {
                middle: { left: x, maxWidth: 2 * Math.min(x, width - x) },
                right: { left: x, maxWidth: width - x },
                left: { right: width - x, maxWidth: x },
              }[side]
              const { passed, graded } = tallies[0]
              const figure =
                graded > 0
                  ? `${formatPercent(passed / graded)}, ${detailOf(tallies[0])}`
                  : "not run"
              return (
                <span key={task} data-mark-id={task}>
                  <button
                    type="button"
                    title={task}
                    aria-label={`${task}: ${label} ${figure}. ${openHint}`}
                    tabIndex={tabIndexOf(task)}
                    onClick={() => onTaskOpen(task)}
                    onFocus={() => setActiveIndex(index)}
                    onBlur={() => setActiveIndex(null)}
                    className={cn(
                      "absolute w-max -translate-y-1/2 cursor-pointer truncate rounded-sm font-mono text-[10px] leading-4 text-muted outline-ring hover:text-text focus-visible:outline-2",
                      side === "middle" && "-translate-x-1/2",
                      activeIndex === index && "text-text",
                      isBare && "sr-only"
                    )}
                    style={isBare ? undefined : { top: y, ...place }}
                  >
                    {task}
                  </button>
                </span>
              )
            })}
          </div>
        </>
      )}
      {active && tip && (
        <Readout
          x={tip.x}
          width={width}
          vertical={
            tip.y > center.y
              ? { bottom: height - tip.y + 8 }
              : { top: tip.y + 8 }
          }
          className="grid-cols-[1fr_auto_auto]"
        >
          <span className="col-span-3 text-xs text-muted">{active.task}</span>
          <span className={COLORS[color].text}>{label}</span>
          <span className="text-right">
            {active.tallies[0].graded > 0
              ? formatPercent(
                  active.tallies[0].passed / active.tallies[0].graded
                )
              : "?"}
          </span>
          <span className="text-right text-muted">
            {active.tallies[0].graded > 0
              ? detailOf(active.tallies[0])
              : "not run"}
          </span>
        </Readout>
      )}
    </div>
  )
}
