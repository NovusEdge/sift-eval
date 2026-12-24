import { useMemo } from "react"

import { fetchTrials, type TrialListItem } from "@/lib/api"
import { startTimeRange } from "@/lib/data/dateRange"
import { useFilters } from "@/lib/filters"
import { type ApiState, useApi } from "@/lib/useApi"

type ShownTrials = ApiState<TrialListItem[]> & {
  /** What the filters other than config let through, for a chart that keeps every config. */
  ofEveryConfig: TrialListItem[] | null
}

/** The trials the filters let through. The screen and the panel both walk this list. */
export function useShownTrials(): ShownTrials {
  const { filters } = useFilters()
  const { from, to, config, ...namedFilters } = filters
  const serverFilters = { ...namedFilters, ...startTimeRange(from, to) }
  const answer = useApi(() => fetchTrials(serverFilters), [serverFilters], {
    refetchOnFocus: true,
  })
  // The config filter is applied here, so picking a config loads nothing again. It is the
  // server's `config_slug` match: one slug, exactly.
  const shown = useMemo(
    () =>
      config && answer.data
        ? answer.data.filter((trial) => trial.config_slug === config)
        : answer.data,
    [answer.data, config]
  )
  return { ...answer, data: shown, ofEveryConfig: answer.data }
}
