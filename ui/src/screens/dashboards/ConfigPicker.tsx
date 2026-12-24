import { Combobox as ComboboxPrimitive } from "@base-ui/react/combobox"

import { ConfigLogo } from "@/components/sift/ModelName"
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

const COLUMNS = 3

/** One config, found by typing part of its name. */
export function ConfigPicker({
  label,
  configs,
  value,
  onChange,
}: {
  label: string
  configs: string[]
  value: string
  onChange: (config: string) => void
}) {
  return (
    <div className="flex min-w-0 flex-col gap-2">
      <span className="text-muted">{label}</span>
      <Combobox
        items={configs}
        value={value}
        onValueChange={(config: string | null) => config && onChange(config)}
        // So that Enter after typing picks the first match.
        autoHighlight
        grid
      >
        <ComboboxTrigger
          aria-label={`${label}: ${value}`}
          render={<Button type="button" variant="outline" />}
          className="w-64 justify-between font-mono font-normal"
        >
          <span className="flex min-w-0 items-center gap-2">
            <ConfigLogo config={value} />
            <span className="truncate">{value}</span>
          </span>
        </ComboboxTrigger>
        <ComboboxContent className="w-[46rem]" aria-label={label}>
          <ComboboxInput
            showTrigger={false}
            placeholder="Find config"
            aria-label={`Find ${label.toLowerCase()}`}
          />
          <ComboboxEmpty>No match</ComboboxEmpty>
          <ComboboxList>
            <ConfigRows />
          </ComboboxList>
        </ComboboxContent>
      </Combobox>
    </div>
  )
}

/** The configs that match the search, three to a row. */
function ConfigRows() {
  const matching = ComboboxPrimitive.useFilteredItems<string>()
  const rowStarts = matching
    .map((_config, index) => index)
    .filter((index) => index % COLUMNS === 0)
  return rowStarts.map((start) => (
    <ComboboxPrimitive.Row key={matching[start]} className="grid grid-cols-3">
      {matching.slice(start, start + COLUMNS).map((config, offset) => (
        <ComboboxItem
          key={config}
          value={config}
          index={start + offset}
          className="min-w-0 font-mono"
        >
          <ConfigLogo config={config} />
          <span title={config} className="truncate">
            {config}
          </span>
        </ComboboxItem>
      ))}
    </ComboboxPrimitive.Row>
  ))
}
