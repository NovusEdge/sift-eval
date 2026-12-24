import { useEffect, useEffectEvent, useMemo, useRef, useState } from "react"

import { ChartDialog } from "@/components/sift/ChartDialog"
import { CheckBars } from "@/components/sift/charts/CheckBars"
import { ConsistencyBars } from "@/components/sift/charts/ConsistencyBars"
import {
  itemsInRange,
  type TimeRangeId,
} from "@/components/sift/charts/timeRange"
import { Tile } from "@/components/sift/Tile"
import type { Summary, TrialListItem } from "@/lib/api"
import { consistencyByConfig } from "@/lib/data/consistency"
import { useFilters } from "@/lib/filters"

import { checkCounts } from "./checkCounts"

export function ByCheckTile({ summary }: { summary: Summary }) {
  const { filters } = useFilters()
  const tileRef = useRef<HTMLElement>(null)
  const [isOpen, setIsOpen] = useState(false)
  const checks = checkCounts(summary, filters)
  const bars =
    checks.length > 0 ? (
      <CheckBars
        checks={checks}
        note="a trial can count under more than one check"
      />
    ) : (
      <p className="text-muted">No check has a result.</p>
    )

  return (
    <Tile ref={tileRef} title="By check" onExpand={() => setIsOpen(true)}>
      <div className="flex h-full flex-col gap-4">
        {/* Below the grid the tile is as high as its bars, and a cap would make them scroll. */}
        <div className="flex min-h-0 flex-1 flex-col justify-center @max-[1080px]:*:max-h-none">
          {bars}
        </div>
        <p className="font-mono text-xs text-muted">trials each check failed</p>
      </div>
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

export function ConsistencyTile({ trials }: { trials: TrialListItem[] }) {
  const { setFilters } = useFilters()
  const tileRef = useRef<HTMLElement>(null)
  const [isOpen, setIsOpen] = useState(false)
  const [rangeId, setRangeId] = useState<TimeRangeId>("all")
  const taskCount = useMemo(
    () => new Set(trials.map((trial) => trial.task)).size,
    [trials]
  )

  function filterByConfig(config: string) {
    setFilters({ config })
    // The screen loads again, which removes the segment that had the focus.
    document
      .querySelector<HTMLElement>('[aria-label^="Filter by config"]')
      ?.focus()
  }

  // Set while the dialog closes: filtering at once would remove it in the middle of its motion.
  const pickedConfig = useRef<string>(null)
  function closeThenFilter(config: string) {
    pickedConfig.current = config
    setIsOpen(false)
  }
  function applyPickedConfig() {
    if (pickedConfig.current === null) return
    filterByConfig(pickedConfig.current)
    pickedConfig.current = null
  }

  return (
    <Tile
      ref={tileRef}
      title="Consistency"
      onExpand={() => setIsOpen(true)}
      actions={
        <span className="font-mono text-xs text-muted">
          {taskCount} {taskCount === 1 ? "task" : "tasks"}
        </span>
      }
    >
      <FailureConsistency trials={trials} onConfigPick={filterByConfig} />
      <ChartDialog
        open={isOpen}
        onOpenChange={setIsOpen}
        originRef={tileRef}
        title="Consistency"
        range={{ value: rangeId, onChange: setRangeId }}
      >
        <FailureConsistency
          trials={itemsInRange(trials, rangeId, (trial) => trial.started_at)}
          onConfigPick={closeThenFilter}
        />
        <OnUnmount run={applyPickedConfig} />
      </ChartDialog>
    </Tile>
  )
}

function FailureConsistency({
  trials,
  onConfigPick,
}: {
  trials: TrialListItem[]
  onConfigPick: (config: string) => void
}) {
  const rows = consistencyByConfig(trials)
  if (rows.length === 0) {
    return <p className="text-muted">No trial has a verdict.</p>
  }
  return (
    <ConsistencyBars
      rows={rows}
      show="failures"
      onSegmentClick={onConfigPick}
    />
  )
}

/** Inside a ChartDialog it runs when the closing motion ends, which is when the content goes. */
function OnUnmount({ run }: { run: () => void }) {
  const runLatest = useEffectEvent(run)
  useEffect(() => () => runLatest(), [])
  return null
}
