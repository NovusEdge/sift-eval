import { createContext, useContext } from "react"

import { fetchUndecided } from "@/lib/api"
import { startTimeRange } from "@/lib/data/dateRange"
import { decisionProgress, undecidedLines } from "@/lib/data/undecided"
import { useFilters } from "@/lib/filters"
import { useApi } from "@/lib/useApi"

/**
 * The behaviours of the current filters. The app holds one for the sidebar and the screens, so
 * that a save in the list reaches the counts shown outside it. It asks only when wanted.
 */
export function useUndecidedReport(evalName: string, isWanted: boolean) {
  const { from, to, ...namedFilters } = useFilters().filters
  const filters = { ...namedFilters, ...startTimeRange(from, to) }
  const report = useApi(
    async () => (isWanted ? fetchUndecided(filters) : null),
    [evalName, isWanted, filters],
    { refetchOnFocus: true }
  )
  const toDecide = report.data && countToDecide(report.data)
  return { report, filters, toDecide }
}

export type Undecided = ReturnType<typeof useUndecidedReport>

export const UndecidedContext = createContext<Undecided | null>(null)

export function useUndecided(): Undecided {
  const undecided = useContext(UndecidedContext)
  if (!undecided)
    throw new Error("useUndecided needs UndecidedContext above it")
  return undecided
}

function countToDecide(report: Parameters<typeof undecidedLines>[0]): number {
  const { lines, decided } = undecidedLines(report)
  const progress = decisionProgress(lines, decided)
  return progress ? progress.total - progress.decided : 0
}
