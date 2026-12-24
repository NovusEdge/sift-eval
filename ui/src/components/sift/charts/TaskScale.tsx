import { scaleLinear } from "d3-scale"

/** A ruler of task counts, from 0 to `most`, over bars that share its width. */
export function TaskScale({ most }: { most: number }) {
  return (
    <div aria-hidden className="relative h-6 border-b border-line text-muted">
      {ticksTo(most).map((tick) => (
        <span
          key={tick}
          className="absolute bottom-0 flex -translate-x-1/2 flex-col items-center"
          style={{ left: `${(tick / most) * 100}%` }}
        >
          {tick}
          <span className="h-1 w-px bg-line" />
        </span>
      ))}
    </div>
  )
}

/** Whole numbers, ending at `most` itself. */
function ticksTo(most: number): number[] {
  // Asking for no more ticks than tasks keeps d3 from stepping by fractions.
  const ticks = scaleLinear().domain([0, most]).ticks(Math.min(most, 8))
  const step = ticks[1] - ticks[0]
  const last = ticks[ticks.length - 1]
  if (last === most) return ticks
  // A last tick closer than half a step would print over the end one.
  const kept = most - last < step / 2 ? ticks.slice(0, -1) : ticks
  return [...kept, most]
}
