import { useMemo } from "react"

import { fetchSummary, type TrialListItem } from "@/lib/api"
import { startTimeRange } from "@/lib/data/dateRange"
import { findFindings } from "@/lib/data/findings"
import { useFilters } from "@/lib/filters"
import { useApi } from "@/lib/useApi"

/**
 * The trials not passed of the finding with this id, which the panel's previous and next walk.
 * Undefined without an id, until the summary loads, and when no finding has the id any more.
 */
export function useFindingWalk(
  findingId: string | undefined,
  shownTrials: TrialListItem[] | null
): TrialListItem[] | undefined {
  const { filters } = useFilters()
  const { experiment, batch, agent, from, to, config, task } = filters
  const serverFilters = {
    experiment,
    batch,
    agent,
    ...startTimeRange(from, to),
  }
  // A check's finding is read from the summary, so no finding is known without it.
  const { data: summary } = useApi(
    () => (findingId ? fetchSummary(serverFilters) : Promise.resolve(null)),
    [serverFilters, Boolean(findingId)],
    { refetchOnFocus: true }
  )
  return useMemo(() => {
    if (!findingId || !summary || !shownTrials) return undefined
    return findFindings(shownTrials, summary, { config, task }).find(
      (finding) => finding.id === findingId
    )?.notPassed
  }, [findingId, summary, shownTrials, config, task])
}
