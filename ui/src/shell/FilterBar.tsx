import { Popover } from "@base-ui/react/popover"
import { ChevronDown, X } from "lucide-react"
import { useState } from "react"

import { BatchRename } from "@/components/sift/BatchRename"
import { batchOption } from "@/components/sift/format"
import { Button } from "@/components/ui/button"
import {
  Combobox,
  ComboboxContent,
  ComboboxEmpty,
  ComboboxInput,
  ComboboxItem,
  ComboboxList,
  ComboboxTrigger,
} from "@/components/ui/combobox"
import { Input } from "@/components/ui/input"
import type { BatchProgress, Summary, TrialListItem } from "@/lib/api"
import { type Agent, distinctAgents } from "@/lib/data/agents"
import { groupByBatch, UNTRACKED } from "@/lib/data/batches"
import { stoppedText } from "@/lib/data/runProgress"
import { shownBatch } from "@/lib/data/shownBatch"
import { ALL_BATCHES, asksForAllBatches } from "@/lib/filterQuery"
import { type FilterName, type Filters, useFilters } from "@/lib/filters"
import { useSearch } from "@/lib/route"
import { cn } from "@/lib/utils"

import { useEvalData } from "./evalData"
import { filterControlId } from "./filterControl"
import { BatchMoon } from "./RunBar"
import { useRunningIds, useRuns } from "./runs"
import { useShowsNewestBatch } from "./useOverviewBatch"

type Option = {
  value: string
  label: string
  /** Set on the options that stand for one batch, which can be renamed. */
  batch?: { name?: string; stamp: string }
}
type ChoiceName = Exclude<FilterName, "from" | "to">

export function FilterBar() {
  const { summary, trials } = useEvalData()
  const { filters, setFilters, clearFilters } = useFilters()
  const asksForAll = asksForAllBatches(useSearch())
  const isOverview = useShowsNewestBatch()
  const options = filterOptions(trials.data ?? [], summary.data)
  // Where each stood when "More" was opened: moving it out from under a half-typed date
  // would take the box away.
  const [atOpen, setAtOpen] = useState<{
    agent: boolean
    dates: boolean
  } | null>(null)
  const hasDates = Boolean(filters.from || filters.to)
  const isAgentOutside = atOpen ? atOpen.agent : Boolean(filters.agent)
  const areDatesOutside = atOpen ? atOpen.dates : hasDates
  const hasClear = Object.keys(filters).length > 0 || (isOverview && asksForAll)

  const choice = (name: ChoiceName) => (
    <FilterChoice
      name={name}
      value={filters[name]}
      items={[{ value: "", label: `Any ${name}` }, ...options[name]]}
      onChange={(value) => setFilters({ [name]: value })}
    />
  )
  const dates = (
    <DateRange filters={filters} onChange={(change) => setFilters(change)} />
  )

  return (
    <div
      role="group"
      aria-label="Filters"
      title={
        trials.error && !trials.data
          ? `Could not load the choices: ${trials.error.message}`
          : undefined
      }
      className="flex flex-wrap items-center gap-2"
    >
      {isOverview ? (
        <OverviewBatchChoice
          trials={trials.data ?? []}
          batches={options.batch}
          asksForAll={asksForAll}
        />
      ) : (
        choice("batch")
      )}
      {choice("experiment")}
      {choice("config")}
      {choice("task")}
      {isAgentOutside && choice("agent")}
      {areDatesOutside && dates}
      {!(isAgentOutside && areDatesOutside) && (
        <Popover.Root
          onOpenChange={(open) =>
            setAtOpen(
              open ? { agent: Boolean(filters.agent), dates: hasDates } : null
            )
          }
        >
          <Popover.Trigger
            render={<Button variant="ghost" />}
            className="rounded-full font-normal text-muted"
          >
            More
            <ChevronDown aria-hidden />
          </Popover.Trigger>
          <Popover.Portal>
            <Popover.Positioner sideOffset={8} align="start" className="z-50">
              <Popover.Popup
                aria-label="More filters"
                className="flex flex-col items-start gap-3 rounded-xl border border-line bg-surface p-3 text-sm text-text outline-none"
              >
                {!isAgentOutside && choice("agent")}
                {!areDatesOutside && (
                  <div className="flex items-center gap-2">{dates}</div>
                )}
              </Popover.Popup>
            </Popover.Positioner>
          </Popover.Portal>
        </Popover.Root>
      )}
      {hasClear && (
        <Button
          variant="secondary"
          size="icon-sm"
          className="rounded-full"
          title="Clear filters"
          aria-label="Clear filters"
          onClick={clearFilters}
        >
          <X aria-hidden />
        </Button>
      )}
    </div>
  )
}

/** On Overview no batch in the address means the newest one, so "every batch" is a choice. */
function OverviewBatchChoice({
  trials,
  batches,
  asksForAll,
}: {
  trials: TrialListItem[]
  batches: Option[]
  asksForAll: boolean
}) {
  const { filters, setFilters } = useFilters()
  const all: Option = { value: ALL_BATCHES, label: "All batches" }
  const running = useRunningIds()
  const { batch: newestId, skipsRunning } = shownBatch(
    trials,
    { ...filters, batch: undefined },
    false,
    running
  )
  const newestBatch = batches.find(({ value }) => value === newestId)
  const which = skipsRunning ? "Newest finished batch" : "Newest batch"
  // Without `batch`: this stands for whichever batch is newest, and is not where one is renamed.
  const newest: Option | null = newestBatch
    ? { value: "", label: `${which} · ${newestBatch.label}` }
    : null
  const value = filters.batch ?? (asksForAll ? ALL_BATCHES : "")

  return (
    <FilterChoice
      name="batch"
      value={value || undefined}
      unset={newest ?? all}
      items={[...(newest ? [newest] : []), all, ...batches]}
      onChange={(batch) => setFilters({ batch })}
    />
  )
}

function FilterChoice({
  name,
  value,
  unset,
  items,
  onChange,
}: {
  name: ChoiceName
  value: string | undefined
  /** What stands for no value and is written on the control. Without it the name is. */
  unset?: Option
  items: Option[]
  onChange: (value: string | undefined) => void
}) {
  const { batches: runs } = useRuns()
  // A link can carry a value this eval has no trial for.
  const selected = value
    ? (items.find((option) => option.value === value) ?? {
        value,
        label: value,
      })
    : (unset ?? items[0])
  const description = `Filter by ${name}: ${selected.label}`
  const isWritten = Boolean(value || unset)

  return (
    <Combobox
      items={items}
      value={selected}
      onValueChange={(option) => onChange(option?.value || undefined)}
      isItemEqualToValue={(item, current) => item.value === current.value}
      // So that Enter after typing takes the first match; without it Enter only closes the list.
      autoHighlight
    >
      <ComboboxTrigger
        id={filterControlId(name)}
        title={description}
        aria-label={description}
        // More than the entry that stands for no value.
        disabled={items.length <= 1}
        render={<Button variant="outline" />}
        className={cn(
          "rounded-full font-normal",
          isWritten ? "text-text" : "text-muted"
        )}
      >
        <span
          className={cn(
            "truncate",
            // Only a batch's id, at the end of its label, tells it from one of the same minute.
            unset ? "max-w-96" : name === "batch" ? "max-w-60" : "max-w-32",
            isWritten && "font-mono"
          )}
        >
          {isWritten ? selected.label : name}
        </span>
      </ComboboxTrigger>
      <ComboboxContent
        align="start"
        className={unset || name === "batch" ? "w-96" : "w-64"}
      >
        <ComboboxInput
          showTrigger={false}
          placeholder={`Find ${name}`}
          aria-label={`Find ${name}`}
        />
        <ComboboxEmpty>No match</ComboboxEmpty>
        <ComboboxList>
          {(option: Option) =>
            option.batch ? (
              <BatchRename
                key={option.value}
                batchId={option.value}
                name={option.batch.name}
              >
                <ComboboxItem value={option} className="min-w-0 flex-1">
                  <BatchOption
                    {...option.batch}
                    run={runs.find((run) => run.batch_id === option.value)}
                  />
                </ComboboxItem>
              </BatchRename>
            ) : (
              <ComboboxItem key={option.value} value={option}>
                <span className="min-w-0 break-words">{option.label}</span>
              </ComboboxItem>
            )
          }
        </ComboboxList>
      </ComboboxContent>
    </Combobox>
  )
}

/** A batch's row, with how far it got while it runs or when it stopped short. */
function BatchOption({
  run,
  ...batch
}: {
  name?: string
  stamp: string
  run: BatchProgress | undefined
}) {
  if (run?.state === "running") {
    return (
      <span className="flex min-w-0 flex-1 items-center gap-2">
        <BatchMoon state="running" />
        <BatchOptionText {...batch} />
        <span className="ml-auto shrink-0 text-xs">
          {run.finished} / {run.planned}
        </span>
      </span>
    )
  }
  if (run?.state === "stopped") {
    return (
      <span className="flex min-w-0 flex-1 flex-wrap items-center justify-between gap-x-2">
        <BatchOptionText {...batch} />
        <span className="text-xs text-muted">{stoppedText(run)}</span>
      </span>
    )
  }
  return <BatchOptionText {...batch} />
}

function BatchOptionText({ name, stamp }: { name?: string; stamp: string }) {
  if (!name) return <span className="min-w-0 break-words">{stamp}</span>
  return (
    <span className="flex min-w-0 flex-col">
      <span title={name} className="truncate">
        {name}
      </span>
      <span className="truncate text-xs text-muted">{stamp}</span>
    </span>
  )
}

/** A date in use keeps both boxes shown, as with the choices. */
function DateRange({
  filters: { from, to },
  onChange,
}: {
  filters: Filters
  onChange: (change: Filters) => void
}) {
  return (
    <>
      <DateInput
        name="from"
        label="From date (UTC)"
        value={from}
        max={to}
        onChange={(day) => onChange({ from: day })}
      />
      <span aria-hidden className="text-sm text-muted">
        to
      </span>
      <DateInput
        name="to"
        label="To date (UTC)"
        value={to}
        min={from}
        onChange={(day) => onChange({ to: day })}
      />
    </>
  )
}

function DateInput({
  name,
  label,
  value = "",
  onChange,
  ...limits
}: {
  name: "from" | "to"
  label: string
  value: string | undefined
  onChange: (day: string | undefined) => void
  min?: string
  max?: string
}) {
  return (
    <Input
      id={filterControlId(name)}
      type="date"
      title={label}
      aria-label={label}
      value={value}
      onChange={(event) => onChange(event.target.value || undefined)}
      className={cn(
        "h-8 w-36 px-2 font-mono text-sm md:text-sm",
        !value && "text-muted"
      )}
      {...limits}
    />
  )
}

/**
 * Untracked trials have no batch or experiment option: the server matches both filters
 * against the recorded value and has no name for a missing one.
 */
function filterOptions(
  trials: readonly TrialListItem[],
  summary: Summary | null
): Record<ChoiceName, Option[]> {
  const batches = groupByBatch(trials).filter(({ id }) => id !== UNTRACKED)
  return {
    experiment: namedOptions(trials.flatMap((trial) => trial.experiment ?? [])),
    batch: batches.reverse().map(batchOption),
    agent: distinctAgents(trials, summary ?? { configs: {} }).map((agent) => ({
      value: agent.agentId,
      label: agentLabel(agent),
    })),
    config: namedOptions(trials.map((trial) => trial.config_slug)),
    task: namedOptions(trials.map((trial) => trial.task)),
  }
}

function namedOptions(names: string[]): Option[] {
  return [...new Set(names)]
    .sort()
    .map((name) => ({ value: name, label: name }))
}

/** Ends in the id because two agents can share a program, version and model. */
function agentLabel({ program, version, model, agentId }: Agent): string {
  return [program, version, model, agentId].filter(Boolean).join(" ")
}
