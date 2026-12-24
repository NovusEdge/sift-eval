import { fetchTrials, type TrialListItem } from "@/lib/api"
import { startTimeRange } from "@/lib/data/dateRange"
import { useFilters } from "@/lib/filters"
import { type ApiState, useApi } from "@/lib/useApi"

/** The trials the filters let through. The grid and the panel both walk this list. */
export function useShownTrials(): ApiState<TrialListItem[]> {
  const { filters } = useFilters()
  const { from, to, ...namedFilters } = filters
  const serverFilters = { ...namedFilters, ...startTimeRange(from, to) }
  return useApi(() => fetchTrials(serverFilters), [serverFilters], {
    refetchOnFocus: true,
  })
}
