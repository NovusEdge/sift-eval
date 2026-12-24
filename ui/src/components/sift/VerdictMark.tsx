import type { TrialVerdict } from "@/lib/api"
import { cn } from "@/lib/utils"

export const VERDICT_LABEL: Record<TrialVerdict, string> = {
  pass: "passed",
  fail: "failed",
  uncertain: "undecided",
  error: "grading error",
  ungraded: "not graded",
}

// An error and an ungraded trial have no verdict, so they get their own shape in grey.
const NO_VERDICT = "size-full rounded-[2px] border border-dashed border-muted"

const SHAPE: Record<TrialVerdict, string> = {
  pass: "rounded-full bg-muted-foreground",
  fail: "size-full rounded-[2px] bg-fail",
  uncertain: "size-full rounded-[2px] border-2 border-undecided",
  error: NO_VERDICT,
  ungraded: NO_VERDICT,
}

/** One trial's verdict. `subject` says which trial it is, for a mark among many. */
export function VerdictMark({
  verdict,
  size = 18,
  subject,
  onClick,
  tabIndex,
  hasHoverCard = false,
}: {
  verdict: TrialVerdict
  size?: 10 | 18
  subject?: string
  onClick?: () => void
  /** Drops the browser's own tooltip, which would lie over the card. No effect without `onClick`. */
  hasHoverCard?: boolean
  /** For a grid of marks that is one tab stop. No effect without `onClick`. */
  tabIndex?: number
}) {
  const verdictLabel = VERDICT_LABEL[verdict]
  const label = subject ? `${subject}: ${verdictLabel}` : verdictLabel
  const box = cn(
    "inline-flex shrink-0 items-center justify-center",
    size === 18 ? "size-[18px]" : "size-[10px]"
  )
  const shape = (
    <span
      className={cn(
        SHAPE[verdict],
        verdict === "pass" && (size === 18 ? "size-1.5" : "size-1")
      )}
    />
  )
  if (!onClick) {
    return (
      <span role="img" title={label} aria-label={label} className={box}>
        {shape}
      </span>
    )
  }
  return (
    <button
      type="button"
      title={hasHoverCard ? undefined : label}
      aria-label={label}
      onClick={onClick}
      tabIndex={tabIndex}
      className={cn(
        box,
        "cursor-pointer rounded-[2px] outline-offset-2 outline-ring hover:outline-1 focus-visible:outline-2"
      )}
    >
      {shape}
    </button>
  )
}
