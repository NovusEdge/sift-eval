import { useState } from "react"

import { Button } from "@/components/ui/button"
import type { VerdictChange } from "@/lib/api"

import { TrialLink, Verdict } from "./parts"

const TRIALS_AT_FIRST = 20

const COLUMNS = "grid grid-cols-[minmax(0,1fr)_5.5rem_5.5rem] gap-4 px-4"

export function VerdictChangeRows({
  changes,
}: {
  changes: readonly VerdictChange[]
}) {
  const [showsAll, setShowsAll] = useState(false)
  if (changes.length === 0) return null
  const shown = showsAll ? changes : changes.slice(0, TRIALS_AT_FIRST)
  return (
    <div className="text-sm">
      <div role="table" className="rounded-sm border border-line">
        <div role="row" className={`${COLUMNS} py-2 text-xs text-muted`}>
          <span role="columnheader">trial</span>
          <span role="columnheader">before</span>
          <span role="columnheader">now</span>
        </div>
        {shown.map((change) => (
          <div
            role="row"
            key={`${change.task}/${change.config_slug}/${change.trial_id}`}
            className={`${COLUMNS} items-center border-t border-line py-3`}
          >
            <span role="cell" className="min-w-0">
              <TrialLink trial={change} />
            </span>
            <span role="cell">
              <Verdict verdict={change.before} />
            </span>
            <span role="cell">
              <Verdict verdict={change.after} />
            </span>
          </div>
        ))}
      </div>
      {shown.length < changes.length && (
        <Button
          variant="outline"
          size="sm"
          className="mt-3"
          onClick={() => setShowsAll(true)}
        >
          Show all {changes.length} trials
        </Button>
      )}
    </div>
  )
}
