import { Combobox as ComboboxPrimitive } from "@base-ui/react/combobox"
import { ChevronsUpDown, Search } from "lucide-react"
import { useMemo, useState } from "react"

import { ConfigLogo } from "@/components/sift/ModelName"
import { VerdictMark } from "@/components/sift/VerdictMark"
import {
  Combobox,
  ComboboxContent,
  ComboboxItem,
  ComboboxList,
} from "@/components/ui/combobox"
import type { TrialListItem } from "@/lib/api"
import { formatCost } from "@/lib/data/cost"
import { cn } from "@/lib/utils"
import {
  drawnRows,
  MOST_ROWS,
  type PickerRow,
  pickerRows,
} from "@/screens/failures/trialPosition"
import { formatDuration } from "@/screens/failures/trialText"

/** Above this many trials the search field shows before anything is typed. */
const LONG_SET = 10

// In a narrow window task and reason give way first: configs often differ only at the end.
const COLUMNS =
  "grid grid-cols-[18px_minmax(0,130px)_minmax(180px,1fr)_minmax(0,128px)_52px_56px] items-center gap-x-3"

/** The counter between previous and next, which opens the set they go through. */
export function TrialPicker({
  trials,
  set,
  step,
  meaning,
  onPick,
}: {
  trials: readonly TrialListItem[]
  set: readonly TrialListItem[]
  step: number
  meaning: string
  onPick: (trial: TrialListItem) => void
}) {
  const rows = useMemo(() => pickerRows(trials, set), [trials, set])
  const [query, setQuery] = useState("")
  const current = rows[step - 1] ?? null
  const { drawn, isCut } = useMemo(
    () => drawnRows(rows, query, current?.trial.trial_id),
    [rows, query, current]
  )
  // Nothing to pick among.
  if (set.length < 2) {
    return (
      <span aria-hidden title={meaning} className="px-3 py-1.5">
        <span className="text-text">{step}</span>
        {` / ${set.length}`}
      </span>
    )
  }
  return (
    <Combobox
      items={rows}
      filteredItems={drawn}
      value={current}
      onValueChange={(row: PickerRow | null) => row && onPick(row.trial)}
      inputValue={query}
      onInputValueChange={setQuery}
      onOpenChange={(open) => open && setQuery("")}
      isItemEqualToValue={(a: PickerRow, b: PickerRow) =>
        a.trial.trial_id === b.trial.trial_id
      }
      itemToStringLabel={() => ""}
      // So that Enter after typing picks the first match.
      autoHighlight
    >
      <ComboboxPrimitive.Trigger
        aria-label={`${meaning}. Pick a trial`}
        title={meaning}
        className="flex cursor-pointer items-center gap-2 rounded-lg border border-line px-3 py-1.5 outline-none hover:bg-raised focus-visible:ring-2 focus-visible:ring-ring data-popup-open:border-accent data-popup-open:bg-raised"
      >
        <span>
          <span className="text-text">{step}</span>
          {` / ${set.length}`}
        </span>
        <ChevronsUpDown aria-hidden className="size-4" />
      </ComboboxPrimitive.Trigger>
      <ComboboxContent
        align="end"
        className="w-[760px] min-w-0"
        aria-label="Trials"
        // The content area, so that the list never covers the sidebar.
        collisionBoundary={document.querySelector("main") ?? undefined}
      >
        {/* Stays in the document when hidden: the list's keys are read from it. */}
        <label
          className={cn(
            "flex items-center gap-3 border-b border-line px-4",
            set.length <= LONG_SET && query === "" && "sr-only"
          )}
        >
          <Search aria-hidden className="size-4 text-muted" />
          <ComboboxPrimitive.Input
            aria-label="Find a trial"
            placeholder="Find a trial"
            className="h-11 w-full bg-transparent font-mono text-sm outline-none placeholder:text-muted"
          />
        </label>
        <div
          aria-hidden
          className={cn(
            COLUMNS,
            "border-b border-line py-2 pr-9 pl-3.5 text-xs text-muted"
          )}
        >
          <span />
          <span>Task</span>
          <span>Config</span>
          <span>Reason</span>
          <span className="text-right">Time</span>
          <span className="text-right">Cost</span>
        </div>
        <ComboboxPrimitive.Empty className="px-4 font-mono text-sm text-muted not-empty:py-6">
          No trial matches
        </ComboboxPrimitive.Empty>
        <ComboboxList className="max-h-[min(540px,calc(var(--available-height)---spacing(28)))]">
          {(row: PickerRow) => <Row key={row.trial.trial_id} row={row} />}
        </ComboboxList>
        {isCut && (
          <p className="border-t border-line px-4 py-2 font-mono text-xs text-muted">
            first {MOST_ROWS} · search to narrow
          </p>
        )}
      </ComboboxContent>
    </Combobox>
  )
}

function Row({ row }: { row: PickerRow }) {
  const { trial, repeat } = row
  // A pass needs no reason; any other trial without one is unknown.
  const reason = trial.reason ?? (trial.verdict === "pass" ? "" : "?")
  return (
    <ComboboxItem
      value={row}
      // The right padding stays clear for the current trial's check mark.
      className={cn(
        COLUMNS,
        "rounded-l-none border-l-2 border-transparent py-2 pl-2 font-mono data-[selected]:border-accent data-[selected]:bg-raised"
      )}
    >
      <VerdictMark verdict={trial.verdict} />
      <span className="truncate" title={trial.task}>
        {trial.task}
      </span>
      <span className="flex min-w-0 items-center gap-2">
        {/* Kept when a model has no mark, so that the names line up. */}
        <span className="flex size-3.5 shrink-0">
          <ConfigLogo config={trial.config_slug} className="size-3.5" />
        </span>
        <span className="truncate" title={trial.config_slug}>
          {trial.config_slug}
        </span>
        {repeat !== null && (
          <span className="text-xs text-muted">#{repeat}</span>
        )}
      </span>
      <span
        className={cn("truncate", trial.verdict === "fail" && "text-fail")}
        title={reason}
      >
        {reason}
      </span>
      <span className="text-right text-muted">
        {formatDuration(trial.duration_ms)}
      </span>
      <span className="text-right text-muted">
        {trial.cost_usd === null ? "?" : formatCost(trial.cost_usd)}
      </span>
    </ComboboxItem>
  )
}
