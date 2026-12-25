import { BarAcross } from "@/components/dither-kit/bar-across"
import { REPEAT_STATES, type RepeatState } from "@/lib/data/consistency"
import { cn } from "@/lib/utils"

import { REPEAT_NAMES } from "./repeatStates"

/**
 * The fill of one state, wherever it appears: a piece of a bar, a cell of a strip or a
 * legend's swatch. Passing is the quiet part and has no dither.
 */
export function RepeatFill({
  state,
  className,
}: {
  state: RepeatState
  className?: string
}) {
  if (state === "pass") {
    return <span aria-hidden className={cn("block bg-line", className)} />
  }
  return (
    <span
      aria-hidden
      className={cn(
        "block overflow-hidden",
        // The stripes' gaps: without it they show the surface and the piece reads as broken.
        state === "mixed" && "bg-undecided/20",
        className
      )}
    >
      <BarAcross
        share={1}
        color={state === "fail" ? "fail" : "undecided"}
        // The plain gradient's dots read as noise on a piece a few px wide.
        variant={state === "fail" ? "solid" : "hatched"}
        className="h-full"
      />
    </span>
  )
}

export function RepeatLegend({ className }: { className?: string }) {
  return (
    <ul
      className={cn(
        "flex flex-wrap gap-x-5 gap-y-1 font-mono text-xs text-muted",
        className
      )}
    >
      {REPEAT_STATES.map((state) => (
        <li key={state} className="flex items-center gap-2">
          <RepeatFill state={state} className="size-3" />
          {REPEAT_NAMES[state]}
        </li>
      ))}
    </ul>
  )
}
