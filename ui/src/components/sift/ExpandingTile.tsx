import { type ReactNode, useRef, useState } from "react"

import type { TrialListItem } from "@/lib/api"
import { type Filters, useFilters } from "@/lib/filters"

import { ChartDialog } from "./ChartDialog"
import {
  itemsInRange,
  rangeStartDay,
  type TimeRangeId,
} from "./charts/timeRange"
import { NothingToDraw } from "./NothingToDraw"
import { Tile } from "./Tile"

type ChartView = {
  isExpanded: boolean
  /** Added to a link to the trials, for the dialog's time range. An unset `from` is absent. */
  rangeFilter: Filters
}

/** A chart computed from trials: the tile shows all of them, the dialog those in range. */
export function ExpandingTile({
  title,
  trials,
  nothingToDraw,
  actions,
  hasRange = true,
  className,
  chartOf,
  keptRange = "all",
  onExpand,
  controlsOf,
  "data-block": block,
}: {
  /** The range the tile draws and the dialog opens on. */
  keptRange?: TimeRangeId
  onExpand?: () => void
  /** Shown in the dialog's header, before the time range. */
  controlsOf?: (
    rangeId: TimeRangeId,
    setRangeId: (rangeId: TimeRangeId) => void
  ) => ReactNode
  /** The name the prune panel hides the tile by. */
  "data-block"?: string
  title: string
  trials: TrialListItem[]
  /** Stands in for the chart when the trials give it nothing to draw, and there is no dialog. */
  nothingToDraw?: string | false
  /** Shown at the right of the header, before the expand control. */
  actions?: ReactNode
  /** False for a chart that a time range cannot change. */
  hasRange?: boolean
  className?: string
  chartOf: (shown: TrialListItem[], view: ChartView) => ReactNode
}) {
  const { filters } = useFilters()
  const tileRef = useRef<HTMLElement>(null)
  const [isOpen, setIsOpen] = useState(false)
  const [rangeId, setRangeId] = useState<TimeRangeId>("all")
  const chartIn = (range: TimeRangeId, isExpanded: boolean) => {
    const startDay = rangeStartDay(trials, range, filters.from)
    return chartOf(
      itemsInRange(trials, range, (trial) => trial.started_at),
      { isExpanded, rangeFilter: startDay ? { from: startDay } : {} }
    )
  }
  const expand = () => {
    // The dialog opens on what the tile shows, whatever range it was closed with.
    setRangeId(keptRange)
    onExpand?.()
    setIsOpen(true)
  }
  return (
    <Tile
      data-block={block}
      ref={tileRef}
      title={title}
      actions={actions}
      onExpand={nothingToDraw ? undefined : expand}
      className={className}
    >
      {nothingToDraw ? (
        <NothingToDraw>{nothingToDraw}</NothingToDraw>
      ) : (
        chartIn(keptRange, false)
      )}
      <ChartDialog
        open={isOpen}
        onOpenChange={setIsOpen}
        originRef={tileRef}
        title={title}
        range={hasRange ? { value: rangeId, onChange: setRangeId } : undefined}
        controls={controlsOf?.(rangeId, setRangeId)}
      >
        {chartIn(rangeId, true)}
      </ChartDialog>
    </Tile>
  )
}
