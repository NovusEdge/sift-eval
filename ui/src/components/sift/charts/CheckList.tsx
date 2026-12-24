import { checkShare } from "@/lib/data/checkCounts"

import { formatPercent, gradingErrors } from "../format"
import type { CheckCount } from "./CheckBars"

/**
 * One line for each check, in the order given: the trials it failed, and their share of the
 * failed trials.
 */
export function CheckList({
  checks,
  failedTrials,
  note,
}: {
  checks: CheckCount[]
  /** A trial counts under each check it failed, so the shares can add up to more than all. */
  failedTrials: number
  /** Printed under the lines. */
  note?: string
}) {
  return (
    <div className="flex max-h-full min-h-0 flex-col gap-4 font-mono">
      <ul className="min-h-0 divide-y divide-line overflow-y-auto border-y border-line text-sm">
        {checks.map(({ name, fail, uncertain, error, ...check }) => {
          const ratio = checkShare(
            { fail, failedTrials: check.failedTrials ?? null },
            failedTrials
          )
          const share = ratio === null ? null : formatPercent(ratio)
          // The count the share is a share of, so that the two figures of a line agree.
          const failed = check.failedTrials ?? fail
          const elsewhere = fail - failed
          const counts = [`${failed} failed`, `${uncertain} undecided`]
          if (elsewhere > 0) {
            counts.push(
              `${elsewhere} more failed on trials that an error in grading left without a verdict`
            )
          }
          if (error) counts.push(gradingErrors(error))

          const spoken = [`${failed} failed`]
          if (share) spoken.push(`${share} of failed trials`)
          if (uncertain > 0) spoken.push(`${uncertain} undecided`)
          if (error) spoken.push(gradingErrors(error))

          return (
            <li key={name} title={`${name}: ${counts.join(", ")}`}>
              <span className="sr-only">{`${name}: ${spoken.join(", ")}`}</span>
              <span aria-hidden className="flex items-baseline gap-4 py-3">
                <span className="min-w-0 flex-1 wrap-anywhere">
                  {name}
                  {!!error && (
                    <span className="block text-xs text-muted">
                      {gradingErrors(error)}
                    </span>
                  )}
                </span>
                <span className="whitespace-nowrap">
                  {failed}
                  {uncertain > 0 && (
                    <span className="text-undecided">
                      {" + "}
                      {uncertain}
                    </span>
                  )}
                </span>
                <span className="w-[4ch] text-right text-muted">
                  {share ?? "–"}
                </span>
              </span>
            </li>
          )
        })}
      </ul>
      {note && <p className="shrink-0 text-xs text-muted">{note}</p>}
    </div>
  )
}
