import { useMemo } from "react"

import { shownBatch } from "@/lib/data/shownBatch"
import { asksForAllBatches } from "@/lib/filterQuery"
import { type Filters, useFilters } from "@/lib/filters"
import { useRoute, useSearch } from "@/lib/route"

import { useEvalData } from "./evalData"
import { useRunningIds } from "./runs"

/**
 * On Overview, and on Observations which shows its cards, an address with no batch means the
 * newest one.
 */
export function useShowsNewestBatch(): boolean {
  const { screen } = useRoute()
  return screen === "overview" || screen === "observations"
}

/** What Overview shows of the batches. */
export function useOverviewBatch() {
  const { trials } = useEvalData()
  const { filters } = useFilters()
  const asksForAll = asksForAllBatches(useSearch())
  const isOverview = useShowsNewestBatch()
  const running = useRunningIds()
  const shown = useMemo(
    () => shownBatch(trials.data ?? [], filters, asksForAll, running),
    [trials.data, filters, asksForAll, running]
  )
  /**
   * For a link out of Overview, so that it opens on the batch that was looked at: the newest
   * batch is in no address to carry over. On another screen the filters come back unchanged.
   */
  const withShownBatch = (changes: Filters): Filters =>
    isOverview && shown.isNewest ? { batch: shown.batch, ...changes } : changes

  return { ...shown, asksForAll, withShownBatch }
}
