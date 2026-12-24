import type { Summary } from "@/lib/api"
import { checkCounts } from "@/lib/data/checkCounts"
import { useFilters } from "@/lib/filters"
import { Link } from "@/lib/route"
import { useOverviewBatch } from "@/shell/useOverviewBatch"

import { failureLines } from "./failureLines"
import type { TaskShares } from "./taskShares"

/** Under a config's radar: what it fails and on which check, as a way into Failures. */
export function CellFailures({
  config,
  shares,
  summary,
}: {
  config: string
  shares: TaskShares | undefined
  /** Under the filters; null while it loads. */
  summary: Summary | null
}) {
  const { task } = useFilters().filters
  const { withShownBatch } = useOverviewBatch()
  const lines = failureLines(
    shares,
    summary ? checkCounts(summary, { config, task }) : []
  )
  return (
    <Link
      to="/failures"
      filters={withShownBatch({ config })}
      className="flex flex-col rounded-sm text-center text-xs outline-ring hover:bg-raised focus-visible:outline-2"
    >
      <span>{lines.tasks}</span>
      {lines.checks && <span className="text-muted">{lines.checks}</span>}
    </Link>
  )
}
