import type { LucideIcon } from "lucide-react"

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
      data-block="dialog.range-buttons"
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
  size = "lg",
  "data-block": block,
}: {
  /** "sm" fits a tile's header. */
  size?: "sm" | "lg"
  /** The name the prune panel hides the control by. */
  "data-block"?: string
  /** For screen readers. */
  name: string
  /**
   * `label` is the full name of a choice, where its id is short for it. With an `icon` the
   * choice is drawn as the icon alone, and the label names it.
   */
  items: readonly {
    id: Id
    /** Written on the choice in place of its id. */
    text?: string
    label?: string
    icon?: LucideIcon
    block?: string
  }[]
  value: Id
  onChange: (value: Id) => void
}) {
  return (
    <ToggleGroup
      data-block={block}
      aria-label={name}
      variant="outline"
      size={size}
      spacing={0}
      value={[value]}
      // Pressing the chosen one again would clear it; one is always chosen.
      onValueChange={([chosen]) => chosen && onChange(chosen as Id)}
    >
      {items.map(({ id, text, label, icon: Icon, block }) => (
        <ToggleGroupItem
          key={id}
          data-block={block}
          value={id}
          title={label}
          aria-label={label}
          className="px-3.5! font-mono font-normal text-muted aria-pressed:bg-raised aria-pressed:text-text"
        >
          {Icon ? <Icon aria-hidden /> : (text ?? id)}
        </ToggleGroupItem>
      ))}
    </ToggleGroup>
  )
}
