import type { CheckTally } from "@/lib/api"

import { gradingErrors } from "../format"
import { ShareBar } from "../ShareBar"

export type CheckCount = { name: string } & Pick<
  CheckTally,
  "fail" | "uncertain"
> &
  /** Trials the check could not grade: written beside the bar and not part of it. */
  Partial<Pick<CheckTally, "error">> & {
    /** The trials it failed that were graded `fail`, where the server says. */
    failedTrials?: number | null
  }

/** The failures to print for a check: the server's count of failed trials where it gives one. */
export const failedOf = ({ fail, failedTrials }: CheckCount) =>
  failedTrials ?? fail

/** The `note` for bars by check, whose counts can add up to more than the failed trials. */
export const BY_CHECK_NOTE = "a trial counts under each check it failed"

/**
 * One bar for each check, in the order given. Plain HTML, because dither-kit draws
 * vertical bars only.
 */
export function CheckBars({
  checks,
  note,
  onBarClick,
  clickLabel = ({ name }) => `Open the trials behind ${name}`,
}: {
  checks: CheckCount[]
  /** Printed under the bars, such as which trials the counts cover. */
  note?: string
  onBarClick?: (check: string) => void
  /** What a click on the bar does. The bar's counts follow it, after a colon. */
  clickLabel?: (check: CheckCount) => string
}) {
  const longest = Math.max(
    1,
    ...checks.map((check) => failedOf(check) + check.uncertain)
  )

  return (
    <div className="flex max-h-full min-h-0 flex-col gap-4 font-mono">
      {/* The padding keeps a focused bar's outline inside the scrolling box. */}
      <ul className="-m-1 flex min-h-0 flex-col gap-4 overflow-y-auto p-1 text-sm">
        {checks.map((check) => {
          const { name, uncertain, error } = check
          const counts = [`${failedOf(check)} failed`, `${uncertain} undecided`]
          if (error) counts.push(gradingErrors(error))
          const summary = counts.join(", ")
          if (!onBarClick) {
            return (
              <li key={name} title={`${name}: ${summary}`}>
                <CheckBar check={check} longest={longest} />
              </li>
            )
          }
          const label = `${clickLabel(check)}: ${summary}`
          return (
            <li key={name}>
              <button
                type="button"
                title={label}
                aria-label={label}
                onClick={() => onBarClick(name)}
                className="block w-full cursor-pointer rounded-sm text-left outline-ring hover:bg-raised focus-visible:outline-2"
              >
                <CheckBar check={check} longest={longest} />
              </button>
            </li>
          )
        })}
      </ul>
      {note && <p className="shrink-0 text-xs text-muted">{note}</p>}
    </div>
  )
}

function CheckBar({
  check,
  longest,
}: {
  check: CheckCount
  /** The count that fills the whole width. */
  longest: number
}) {
  const { name, uncertain, error } = check
  const fail = failedOf(check)
  return (
    <span className="flex flex-col gap-2">
      <span className="flex items-baseline gap-4">
        <span className="truncate">{name}</span>
        {!!error && (
          <span className="text-xs whitespace-nowrap text-muted">
            {gradingErrors(error)}
          </span>
        )}
        <span className="ml-auto whitespace-nowrap">
          {fail}
          <span className="sr-only"> failed</span>
          {uncertain > 0 && (
            <span className="text-undecided">
              {" + "}
              {uncertain}
              <span className="sr-only"> undecided</span>
            </span>
          )}
        </span>
      </span>
      <span className="flex flex-col gap-0.5">
        <ShareBar share={fail / longest} color="var(--color-fail)" size="lg" />
        <ShareBar share={uncertain / longest} color="var(--color-undecided)" />
      </span>
    </span>
  )
}
