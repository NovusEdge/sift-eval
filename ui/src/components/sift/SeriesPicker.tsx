import { Combobox as ComboboxPrimitive } from "@base-ui/react/combobox"
import type { ReactNode } from "react"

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
import { rgb, usePalette } from "@/components/dither-kit/palette"
import type { TrialListItem } from "@/lib/api"
import { suitePassRate } from "@/lib/data/passRate"

import { type ChartSeries, MOST_NAMED_LINES } from "./charts/PassRateLine"
import { SeriesSwatch } from "./charts/SeriesShape"
import { formatPercent } from "./format"

/**
 * Picks which configs a chart draws, in the order of `series`. A null choice is the chart's
 * default: the first few, the ones a tile names, unless `isAllByDefault`.
 */
export function SeriesPicker({
  series,
  picked,
  onPick,
  trials,
  isAllByDefault = false,
}: {
  series: ChartSeries[]
  /** The series drawn now. */
  picked: ChartSeries[]
  onPick: (configs: string[] | null) => void
  /** For a chart where a null choice draws every config. */
  isAllByDefault?: boolean
  /** Those in the chart's time range, for each config's pass rate. */
  trials: TrialListItem[]
}) {
  const palette = usePalette()
  const label = `${picked.length} of ${series.length} configs`
  const allConfigs = series.map(({ config }) => config)
  const topConfigs = allConfigs.slice(0, MOST_NAMED_LINES)
  const rateOf = (config: string) => {
    const rate = suitePassRate(
      trials.filter((trial) => trial.config_slug === config)
    )
    return rate === null ? "?" : formatPercent(rate)
  }

  return (
    <Combobox
      multiple
      items={series}
      value={picked}
      onValueChange={(next) => onPick(next.map(({ config }) => config))}
      itemToStringLabel={(entry: ChartSeries) => entry.config}
      isItemEqualToValue={(item, current) => item.config === current.config}
      // So that Enter after typing ticks the first match.
      autoHighlight
      // The arrow keys then move by row and column, which is how the configs are laid out.
      grid
    >
      <ComboboxTrigger
        aria-label={`Configs shown: ${label}`}
        render={<Button variant="outline" />}
        className="font-mono font-normal"
      >
        {label}
      </ComboboxTrigger>
      <ComboboxContent
        align="end"
        className="w-[46rem]"
        aria-label="Configs shown"
      >
        <ComboboxInput
          showTrigger={false}
          placeholder="Find config"
          aria-label="Find config"
        />
        <div className="flex items-center gap-2 px-2 pt-2 text-xs">
          <Button
            variant="secondary"
            size="xs"
            onClick={() => onPick(isAllByDefault ? topConfigs : null)}
          >
            Top {MOST_NAMED_LINES}
          </Button>
          <Button
            variant="secondary"
            size="xs"
            onClick={() => onPick(isAllByDefault ? null : allConfigs)}
          >
            All
          </Button>
        </div>
        <ComboboxEmpty>No match</ComboboxEmpty>
        <ComboboxList>
          <ConfigRows
            renderCell={({ config, color, shape, isDotted }, index) => (
              <ComboboxItem
                key={config}
                index={index}
                value={series.find((entry) => entry.config === config)}
                className="min-w-0 border border-line font-mono data-selected:border-muted data-selected:bg-raised"
              >
                <SeriesSwatch
                  shape={shape}
                  isDotted={isDotted}
                  color={rgb(palette[color].fill)}
                />
                <span title={config} className="min-w-0 flex-1 truncate">
                  {config}
                </span>
                <span className="text-muted">{rateOf(config)}</span>
              </ComboboxItem>
            )}
          />
        </ComboboxList>
      </ComboboxContent>
    </Combobox>
  )
}

const COLUMNS = 3

/** The configs that match the search, three to a row. */
function ConfigRows({
  renderCell,
}: {
  renderCell: (entry: ChartSeries, index: number) => ReactNode
}) {
  const matching = ComboboxPrimitive.useFilteredItems<ChartSeries>()
  const rowStarts = matching
    .map((_entry, index) => index)
    .filter((index) => index % COLUMNS === 0)
  return rowStarts.map((start) => (
    <ComboboxPrimitive.Row
      key={matching[start].config}
      className="grid grid-cols-3 gap-1 not-last:mb-1"
    >
      {matching
        .slice(start, start + COLUMNS)
        .map((entry, offset) => renderCell(entry, start + offset))}
    </ComboboxPrimitive.Row>
  ))
}
