import { Popover } from "@base-ui/react/popover"
import { TriangleAlert } from "lucide-react"

const REASON_TEXT: Record<string, string | undefined> = {
  stale: "stale, the grader has changed since",
  undecided: "undecided",
  "few-trials": "graded in all, too few to rely on",
}

const QUESTION = "What could change this number"

/** The warning beside a number that shaky trials could change; opens the reasons. */
export function TrustMark({
  reasons,
  shakyTrials,
  label,
}: {
  /** A reason without a text of its own, such as a gap in the server's records, shows as is. */
  reasons: { reason: string; count: number }[]
  /** One trial can count under two reasons, so this total cannot come from `reasons`. */
  shakyTrials?: number
  /** What the number is, such as "pass rate". Tells apart two marks in one place. */
  label?: string
}) {
  const name = label ? `${QUESTION} (${label})` : QUESTION
  return (
    <Popover.Root>
      <Popover.Trigger
        title={name}
        aria-label={name}
        className="inline-flex size-6 cursor-pointer items-center justify-center rounded-sm text-undecided outline-ring hover:bg-raised focus-visible:outline-2"
      >
        <TriangleAlert className="size-4" aria-hidden />
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Positioner sideOffset={8} className="z-50">
          <Popover.Popup className="flex flex-col gap-2 rounded-sm border border-line bg-raised px-4 py-3 text-sm text-text outline-none">
            <Popover.Title className="text-xs text-muted">{name}</Popover.Title>
            <ul className="flex flex-col gap-1">
              {reasons.map(({ reason, count }) => (
                <li key={reason} className="flex gap-2">
                  <span className="min-w-6 text-right font-mono">{count}</span>
                  <span>{REASON_TEXT[reason] ?? reason}</span>
                </li>
              ))}
            </ul>
            {shakyTrials !== undefined && (
              <p className="border-t border-line pt-2 text-xs text-muted">
                {shakyTrials} shaky {shakyTrials === 1 ? "trial" : "trials"} in
                all
              </p>
            )}
          </Popover.Popup>
        </Popover.Positioner>
      </Popover.Portal>
    </Popover.Root>
  )
}
