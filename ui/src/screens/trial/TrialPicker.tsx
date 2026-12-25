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
import { type PickerRow, pickerRows } from "@/screens/failures/trialPosition"
import { formatDuration } from "@/screens/failures/trialText"

/** Above this many trials the search field shows before anything is typed. */
const LONG_SET = 10

/** The most rows drawn: 450 took 0.6s to open. A search still looks through the whole set. */
const MOST_ROWS = 200

const COLUMNS =
  "grid grid-cols-[18px_130px_minmax(0,1fr)_128px_52px_56px] items-center gap-x-3"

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
  return (
    <Combobox
      items={rows}
      value={rows[step - 1] ?? null}
      onValueChange={(row: PickerRow | null) => row && onPick(row.trial)}
      inputValue={query}
      onInputValueChange={setQuery}
      onOpenChange={(open) => open && setQuery("")}
      filter={matches}
      limit={MOST_ROWS}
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
        className="flex cursor-pointer items-center gap-2 rounded-sm border border-line px-3 py-1.5 outline-none hover:bg-raised focus-visible:ring-2 focus-visible:ring-ring data-popup-open:border-accent data-popup-open:bg-raised"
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
        <CapNote size={set.length} />
      </ComboboxContent>
    </Combobox>
  )
}

/** Says that the list is cut short, while the set and the search leave more than is drawn. */
function CapNote({ size }: { size: number }) {
  const drawn = ComboboxPrimitive.useFilteredItems().length
  if (size <= MOST_ROWS || drawn < MOST_ROWS) return null
  return (
    <p className="border-t border-line px-4 py-2 font-mono text-xs text-muted">
      first {MOST_ROWS} · search to narrow
    </p>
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
        "border-l-2 border-transparent py-2 pl-2 font-mono data-[selected]:border-accent data-[selected]:bg-raised"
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

/** Every word typed must be in the task or the config. */
function matches({ trial }: PickerRow, query: string): boolean {
  const text = `${trial.task} ${trial.config_slug}`.toLowerCase()
  return query
    .toLowerCase()
    .split(/\s+/)
    .every((word) => text.includes(word))
}
