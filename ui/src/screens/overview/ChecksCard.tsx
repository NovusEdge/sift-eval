import { BarAcross } from "@/components/dither-kit/bar-across"
import { formatPercent, gradingErrors } from "@/components/sift/format"
import { Tile } from "@/components/sift/Tile"
import type { Summary } from "@/lib/api"
import {
  checkCounts,
  checkShare,
  failedTrialCount,
} from "@/lib/data/checkCounts"
import { useFilters } from "@/lib/filters"

export function ChecksCard({ summary }: { summary: Summary | null }) {
  const { config, task } = useFilters().filters
  const checks = summary ? checkCounts(summary, { config, task }) : []
  const allFailed = summary ? failedTrialCount(summary, { config, task }) : 0

  return (
    <Tile title="Share of failed trials, by check">
      {summary && checks.length === 0 && (
        <p className="text-muted">No check has a result.</p>
      )}
      <ul className="flex h-full flex-col gap-6 overflow-y-auto font-mono text-xs">
        {checks.map(({ name, fail, failedTrials, error }) => {
          const failed = failedTrials ?? fail
          const share = checkShare({ fail, failedTrials }, allFailed)
          const counts = [`${failed} of ${allFailed} failed trials`]
          if (error) counts.push(gradingErrors(error))
          return (
            <li
              key={name}
              title={`${name}: ${counts.join(", ")}`}
              className="grid grid-cols-[minmax(0,2fr)_minmax(0,3fr)_4ch] items-center gap-3"
            >
              <span className="truncate">{name}</span>
              <BarAcross
                share={share ?? 0}
                color="silver"
                className="h-3 bg-line/50"
              />
              <span className={share === null ? "text-muted" : undefined}>
                {share !== null
                  ? formatPercent(share)
                  : failed === 0
                    ? "none"
                    : failed}
              </span>
            </li>
          )
        })}
      </ul>
    </Tile>
  )
}
