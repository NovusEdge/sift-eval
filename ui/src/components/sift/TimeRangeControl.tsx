import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"

import { TIME_RANGES, type TimeRangeId } from "./charts/timeRange"

/** Chooses how far back a chart reaches. `itemsInRange` applies the choice. */
export function TimeRangeControl({
  value,
  onChange,
}: {
  value: TimeRangeId
  onChange: (value: TimeRangeId) => void
}) {
  return (
    <SegmentedControl
      name="Time range"
      items={TIME_RANGES}
      value={value}
      onChange={onChange}
    />
  )
}

/** One of a few choices, side by side. */
export function SegmentedControl<Id extends string>({
  name,
  items,
  value,
  onChange,
}: {
  /** For screen readers. */
  name: string
  /** `label` is the full name of a choice, where its id is short for it. */
  items: readonly { id: Id; label?: string }[]
  value: Id
  onChange: (value: Id) => void
}) {
  return (
    <ToggleGroup
      aria-label={name}
      variant="outline"
      size="lg"
      spacing={0}
      value={[value]}
      // Pressing the chosen one again would clear it; one is always chosen.
      onValueChange={([chosen]) => chosen && onChange(chosen as Id)}
    >
      {items.map(({ id, label }) => (
        <ToggleGroupItem
          key={id}
          value={id}
          title={label}
          aria-label={label}
          className="px-3.5! font-mono font-normal text-muted aria-pressed:bg-raised aria-pressed:text-text"
        >
          {id}
        </ToggleGroupItem>
      ))}
    </ToggleGroup>
  )
}
