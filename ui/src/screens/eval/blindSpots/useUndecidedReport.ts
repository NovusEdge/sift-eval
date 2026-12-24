import { fetchUndecided } from "@/lib/api"
import { startTimeRange } from "@/lib/data/dateRange"
import { decisionProgress, undecidedLines } from "@/lib/data/undecided"
import { useFilters } from "@/lib/filters"
import { useApi } from "@/lib/useApi"

/**
 * The behaviours of the current filters. The Eval screen holds one, so that a save in the list
 * reaches the counts shown outside it.
 */
export function useUndecidedReport() {
  const { from, to, ...namedFilters } = useFilters().filters
  const filters = { ...namedFilters, ...startTimeRange(from, to) }
  const report = useApi(() => fetchUndecided(filters), [filters], {
    refetchOnFocus: true,
  })
  const toDecide = report.data && countToDecide(report.data)
  return { report, filters, toDecide }
}

function countToDecide(report: Parameters<typeof undecidedLines>[0]): number {
  const { lines, decided } = undecidedLines(report)
  const progress = decisionProgress(lines, decided)
  return progress ? progress.total - progress.decided : 0
}
