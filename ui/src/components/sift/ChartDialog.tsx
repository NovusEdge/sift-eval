import type { ReactNode, RefObject } from "react"

import type { TimeRangeId } from "./charts/timeRange"
import { GrowingDialog } from "./GrowingDialog"
import { TimeRangeControl } from "./TimeRangeControl"

/**
 * Any chart at full size, grown out of its tile. A caller that gives a `range` draws the
 * chart from `itemsInRange` of its own data.
 */
export function ChartDialog({
  open,
  onOpenChange,
  originRef,
  title,
  range,
  legend,
  children,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  /** The tile it grows from and shrinks back to. */
  originRef: RefObject<Element | null>
  title: string
  /**
   * Leave out for a chart whose data has no dates, such as the counts by check. Start it
   * at "all", so that opening the dialog changes no figure the tile shows.
   */
  range?: { value: TimeRangeId; onChange: (value: TimeRangeId) => void }
  /** A row between the header and the chart. */
  legend?: ReactNode
  /** The chart, which gets all the height that is left. */
  children: ReactNode
}) {
  return (
    <GrowingDialog
      open={open}
      onOpenChange={onOpenChange}
      originRef={originRef}
      title={title}
      controls={range && <TimeRangeControl {...range} />}
    >
      {legend && (
        <div className="flex flex-wrap items-center gap-2">{legend}</div>
      )}
      <div className="min-h-0 flex-1">{children}</div>
    </GrowingDialog>
  )
}
