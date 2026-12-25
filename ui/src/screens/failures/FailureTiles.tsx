import { useEffect, useEffectEvent, useMemo, useRef, useState } from "react"

import { ChartDialog } from "@/components/sift/ChartDialog"
import { CheckList } from "@/components/sift/charts/CheckList"
import { ConsistencyBars } from "@/components/sift/charts/ConsistencyBars"
import {
  itemsInRange,
  rangeStartDay,
  type TimeRangeId,
} from "@/components/sift/charts/timeRange"
import { Tile } from "@/components/sift/Tile"
import type { Summary, TrialListItem } from "@/lib/api"
import { checkCounts, failedTrialCount } from "@/lib/data/checkCounts"
import { consistencyByConfig, gradedTaskCount } from "@/lib/data/consistency"
import { type Filters, useFilters } from "@/lib/filters"
import { focusFilter } from "@/shell/filterControl"

/** The configs the Consistency tile lists before it counts the rest. */
const TILE_ROWS = 11

export function ByCheckTile({ summary }: { summary: Summary }) {
  const { filters } = useFilters()
  const tileRef = useRef<HTMLElement>(null)
  const [isOpen, setIsOpen] = useState(false)
  const checks = checkCounts(summary, filters)
  const bars =
    checks.length > 0 ? (
      <CheckList
        checks={checks}
        failedTrials={failedTrialCount(summary, filters)}
      />
    ) : (
      <p className="text-muted">No check has a result.</p>
    )

  return (
    <Tile ref={tileRef} title="By check" onExpand={() => setIsOpen(true)}>
      {/* The tile is as high as its lines, so a cap on the list would make them scroll. */}
      <div className="h-full *:h-full *:max-h-none *:justify-between">
        {bars}
      </div>
      {/* No time range: the counts come from the server's summary, so each range would need a
          request of its own. The screen's date filter does change them. */}
      <ChartDialog
        open={isOpen}
        onOpenChange={setIsOpen}
        originRef={tileRef}
        title="By check"
      >
        {bars}
      </ChartDialog>
    </Tile>
  )
}

/**
 * Every config stays in the tile while one is picked, so `trials` are the ones the filters
 * other than config let through.
 */
export function ConsistencyTile({ trials }: { trials: TrialListItem[] }) {
  const { filters, setFilters } = useFilters()
  const tileRef = useRef<HTMLElement>(null)
  const [isOpen, setIsOpen] = useState(false)
  const [rangeId, setRangeId] = useState<TimeRangeId>("all")
  const taskCount = useMemo(() => gradedTaskCount(trials), [trials])

  function expand() {
    setRangeId("all")
    setIsOpen(true)
  }

  function pickOrUnpick(config: string) {
    setFilters({ config: config === filters.config ? undefined : config })
  }

  // Set while the dialog closes: filtering at once would remove it in the middle of its motion.
  const pickedFilters = useRef<Filters>(null)
  function closeThenFilter(config: string) {
    const from = rangeStartDay(trials, rangeId, filters.from)
    // An undefined `from` would unset the filter.
    pickedFilters.current = from ? { config, from } : { config }
    setIsOpen(false)
  }
  function applyPickedFilters() {
    if (pickedFilters.current === null) return
    setFilters(pickedFilters.current)
    // A new start date loads the screen again, which removes what had the focus.
    focusFilter("config")
    pickedFilters.current = null
  }

  return (
    <Tile
      ref={tileRef}
      title="Consistency"
      onExpand={expand}
      actions={
        <span className="font-mono text-xs text-muted">
          {taskCount} {taskCount === 1 ? "task" : "tasks"}
        </span>
      }
    >
      <FailureConsistency
        trials={trials}
        pickedConfig={filters.config}
        onConfigPick={pickOrUnpick}
        onExpand={expand}
      />
      <ChartDialog
        open={isOpen}
        onOpenChange={setIsOpen}
        originRef={tileRef}
        title="Consistency"
        range={{ value: rangeId, onChange: setRangeId }}
      >
        <FailureConsistency
          isExpanded
          trials={itemsInRange(trials, rangeId, (trial) => trial.started_at)}
          pickedConfig={filters.config}
          onConfigPick={closeThenFilter}
        />
        <OnUnmount run={applyPickedFilters} />
      </ChartDialog>
    </Tile>
  )
}

function FailureConsistency({
  trials,
  pickedConfig,
  onConfigPick,
  isExpanded,
  onExpand,
}: {
  trials: TrialListItem[]
  pickedConfig: string | undefined
  onConfigPick: (config: string) => void
  isExpanded?: boolean
  onExpand?: () => void
}) {
  const rows = consistencyByConfig(trials)
  if (gradedTaskCount(trials) === 0) {
    return <p className="text-muted">No trial has a verdict.</p>
  }
  return (
    <ConsistencyBars
      rows={rows}
      trials={trials}
      isExpanded={isExpanded}
      // The tile is as high as its rows, so there is no box to measure them against.
      maxRows={TILE_ROWS}
      pickedConfig={pickedConfig}
      onNameClick={onConfigPick}
      onExpand={onExpand}
    />
  )
}

/** Inside a ChartDialog it runs when the closing motion ends, which is when the content goes. */
function OnUnmount({ run }: { run: () => void }) {
  const runLatest = useEffectEvent(run)
  useEffect(() => () => runLatest(), [])
  return null
}
