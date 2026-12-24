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
    <ToggleGroup
      aria-label="Time range"
      variant="outline"
      size="lg"
      spacing={0}
      value={[value]}
      // Pressing the chosen range again would clear it; a range is always chosen.
      onValueChange={([chosen]) => chosen && onChange(chosen as TimeRangeId)}
    >
      {TIME_RANGES.map(({ id, label }) => (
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
