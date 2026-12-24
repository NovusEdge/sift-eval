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
  controls,
  legend,
  children,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  /** The tile it grows from and shrinks back to. */
  originRef: RefObject<Element | null>
  title: string
  /**
   * Leave out for the counts by check, which come from the summary: each range would need a
   * request of its own. Start it at "all", so that opening the dialog changes no figure the
   * tile shows.
   */
  range?: { value: TimeRangeId; onChange: (value: TimeRangeId) => void }
  /** Shown in the header, before the time range. */
  controls?: ReactNode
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
      controls={
        <>
          {controls}
          {range && <TimeRangeControl {...range} />}
        </>
      }
    >
      {legend && (
        <div className="flex flex-wrap items-center gap-2">{legend}</div>
      )}
      <div className="min-h-0 flex-1">{children}</div>
    </GrowingDialog>
  )
}
