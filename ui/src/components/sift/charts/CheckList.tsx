import { BarAcross } from "@/components/dither-kit/bar-across"
import { pickable } from "@/composer/pickable"
import { countPick } from "@/composer/picks"
import { checkShare } from "@/lib/data/checkCounts"

import { formatPercent, gradingErrors } from "../format"
import type { CheckCount } from "./CheckBars"

/**
 * A table of the checks, in the order given: the trials each failed, as a bar and a count,
 * and their share of the failed trials. Undecided trials and grading errors get a column
 * only when some check has one.
 */
export function CheckList({
  checks,
  failedTrials,
}: {
  checks: CheckCount[]
  /** A trial counts under each check it failed, so the shares can add up to more than all. */
  failedTrials: number
}) {
  const hasUndecided = checks.some(({ uncertain }) => uncertain > 0)
  const hasErrors = checks.some(({ error }) => error)
  const counts = 1 + Number(hasUndecided) + Number(hasErrors)
  const columns = {
    gridTemplateColumns: `minmax(0, 2fr) minmax(0, 3fr) repeat(${counts}, 9ch) 5ch`,
  }
  const ROW = "grid items-center gap-x-4"

  return (
    <div className="flex max-h-full min-h-0 flex-col font-mono text-sm">
      <div
        aria-hidden
        style={columns}
        className={`${ROW} pb-2 text-xs text-muted`}
      >
        <span>check</span>
        <span />
        <span className="text-right">failed</span>
        {hasUndecided && <span className="text-right">undecided</span>}
        {hasErrors && <span className="text-right">errors</span>}
        <span className="text-right">share</span>
      </div>
      <ul className="min-h-0 divide-y divide-line overflow-y-auto border-y border-line">
        {checks.map(({ name, fail, uncertain, error, ...check }) => {
          const ratio = checkShare(
            { fail, failedTrials: check.failedTrials ?? null },
            failedTrials
          )
          // The count the share is a share of, so that the two figures of a line agree.
          const failed = check.failedTrials ?? fail
          // No ratio with failures means the count is above all failed trials.
          const share =
            ratio !== null ? formatPercent(ratio) : failed === 0 ? "0%" : "?"
          const elsewhere = fail - failed

          const spoken = [`${failed} failed`, `${share} of failed trials`]
          if (uncertain > 0) spoken.push(`${uncertain} undecided`)
          if (elsewhere > 0) {
            spoken.push(
              `${elsewhere} more failed on trials that an error in grading left without a verdict`
            )
          }
          if (error) spoken.push(gradingErrors(error))
          const sentence = `${name}: ${spoken.join(", ")}`

          return (
            <li
              key={name}
              title={sentence}
              {...pickable(`check:${name}`, () =>
                countPick("check", name, { failed })
              )}
            >
              <span className="sr-only">{sentence}</span>
              <span aria-hidden style={columns} className={`${ROW} py-3`}>
                <span className="truncate">{name}</span>
                <BarAcross
                  share={ratio ?? 0}
                  color="silver"
                  className="h-3 bg-line/50"
                />
                <span className="text-right">{failed}</span>
                {hasUndecided && (
                  <span className="text-right text-undecided">
                    {uncertain || ""}
                  </span>
                )}
                {hasErrors && (
                  <span className="text-right text-muted">{error || ""}</span>
                )}
                <span className="text-right text-muted">{share}</span>
              </span>
            </li>
          )
        })}
      </ul>
    </div>
  )
}
