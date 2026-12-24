import { X } from "lucide-react"

import { formatDayTime, shortBatchId } from "@/components/sift/format"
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
import type { Summary, TrialListItem } from "@/lib/api"
import { type Agent, distinctAgents } from "@/lib/data/agents"
import { groupByBatch, UNTRACKED } from "@/lib/data/batches"
import { type FilterName, useFilters } from "@/lib/filters"
import type { BlockName } from "@/lib/prune"
import { cn } from "@/lib/utils"

import { useEvalData } from "./evalData"
import { filterControlId } from "./filterControl"

type Option = { value: string; label: string }
type ChoiceName = Exclude<FilterName, "from" | "to">

const CHOICES: ChoiceName[] = ["experiment", "batch", "agent", "config", "task"]

/** The names the prune panel hides the choices by. */
const BLOCKS: Record<ChoiceName, BlockName> = {
  experiment: "filters.experiment",
  batch: "filters.batch",
  agent: "filters.agent",
  config: "filters.config",
  task: "filters.task",
}

export function FilterBar() {
  const { summary, trials } = useEvalData()
  const { filters, setFilters, clearFilters } = useFilters()
  const options = filterOptions(trials.data ?? [], summary.data)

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
      {CHOICES.map((name) => (
        <FilterChoice
          key={name}
          name={name}
          value={filters[name]}
          options={options[name]}
          onChange={(value) => setFilters({ [name]: value })}
        />
      ))}
      {/* A date in use keeps both boxes shown, as with the choices. */}
      <div
        data-block={filters.from || filters.to ? undefined : "filters.dates"}
        className="contents"
      >
        <DateInput
          name="from"
          label="From date (UTC)"
          value={filters.from}
          max={filters.to}
          onChange={(from) => setFilters({ from })}
        />
        <span aria-hidden className="text-sm text-muted">
          to
        </span>
        <DateInput
          name="to"
          label="To date (UTC)"
          value={filters.to}
          min={filters.from}
          onChange={(to) => setFilters({ to })}
        />
      </div>
      {Object.keys(filters).length > 0 && (
        <Button
          variant="secondary"
          size="icon-sm"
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

function FilterChoice({
  name,
  value,
  options,
  onChange,
}: {
  name: ChoiceName
  value: string | undefined
  options: Option[]
  onChange: (value: string | undefined) => void
}) {
  const any: Option = { value: "", label: `Any ${name}` }
  // A link can carry a value this eval has no trial for.
  const selected = value
    ? (options.find((option) => option.value === value) ?? {
        value,
        label: value,
      })
    : any
  const description = `Filter by ${name}: ${selected.label}`

  return (
    <Combobox
      items={[any, ...options]}
      value={selected}
      onValueChange={(option) => onChange(option?.value || undefined)}
      isItemEqualToValue={(item, current) => item.value === current.value}
      // So that Enter after typing takes the first match; without it Enter only closes the list.
      autoHighlight
    >
      <ComboboxTrigger
        // A filter in use cannot be hidden, or it could not be seen or cleared.
        data-block={value ? undefined : BLOCKS[name]}
        id={filterControlId(name)}
        title={description}
        aria-label={description}
        disabled={options.length === 0}
        render={<Button variant="outline" />}
        className={cn("font-normal", value ? "text-text" : "text-muted")}
      >
        <span
          className={cn(
            "truncate",
            // Only a batch's id, at the end of its label, tells it from one of the same minute.
            name === "batch" ? "max-w-60" : "max-w-32",
            value && "font-mono"
          )}
        >
          {value ? selected.label : name}
        </span>
      </ComboboxTrigger>
      <ComboboxContent align="start" className="w-64">
        <ComboboxInput
          showTrigger={false}
          placeholder={`Find ${name}`}
          aria-label={`Find ${name}`}
        />
        <ComboboxEmpty>No match</ComboboxEmpty>
        <ComboboxList>
          {(option: Option) => (
            <ComboboxItem key={option.value} value={option}>
              <span className="min-w-0 break-words">{option.label}</span>
            </ComboboxItem>
          )}
        </ComboboxList>
      </ComboboxContent>
    </Combobox>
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
    batch: batches.reverse().map(({ id, startedAt }) => ({
      value: id,
      label: `${formatDayTime(startedAt)} · ${shortBatchId(id)}`,
    })),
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
