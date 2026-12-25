import { useMemo } from "react"

import { shownBatch } from "@/lib/data/shownBatch"
import { asksForAllBatches } from "@/lib/filterQuery"
import { type Filters, useFilters } from "@/lib/filters"
import { useRoute, useSearch } from "@/lib/route"

import { useEvalData } from "./evalData"
import { useRunningIds } from "./runs"

/** What Overview shows of the batches. */
export function useOverviewBatch() {
  const { trials } = useEvalData()
  const { filters } = useFilters()
  const asksForAll = asksForAllBatches(useSearch())
  const isOverview = useRoute().screen === "overview"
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

  return { ...shown, asksForAll, isOverview, withShownBatch }
}
