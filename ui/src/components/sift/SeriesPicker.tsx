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
 * Picks which configs a chart draws, in the order of `series`. A null choice is the first
 * few, the ones a tile names.
 */
export function SeriesPicker({
  series,
  picked,
  onPick,
  trials,
}: {
  series: ChartSeries[]
  /** The series drawn now. */
  picked: ChartSeries[]
  onPick: (configs: string[] | null) => void
  /** Those in the chart's time range, for each config's pass rate. */
  trials: TrialListItem[]
}) {
  const palette = usePalette()
  const label = `${picked.length} of ${series.length} configs`
  const rateOf = (config: string) => {
    const rate = suitePassRate(
      trials.filter((trial) => trial.config_slug === config)
    )
    return rate === null ? "–" : formatPercent(rate)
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
    >
      <ComboboxTrigger
        aria-label={`Configs shown: ${label}`}
        render={<Button variant="outline" />}
        className="font-mono font-normal"
      >
        {label}
      </ComboboxTrigger>
      <ComboboxContent align="end" className="w-80" aria-label="Configs shown">
        <ComboboxInput
          showTrigger={false}
          placeholder="Find config"
          aria-label="Find config"
        />
        <div className="flex items-center gap-2 px-2 pt-2 text-xs">
          <Button variant="secondary" size="xs" onClick={() => onPick(null)}>
            Top {MOST_NAMED_LINES}
          </Button>
          <Button
            variant="secondary"
            size="xs"
            onClick={() => onPick(series.map(({ config }) => config))}
          >
            All
          </Button>
          <span className="mr-7 ml-auto text-muted">pass rate</span>
        </div>
        <ComboboxEmpty>No match</ComboboxEmpty>
        <ComboboxList>
          {({ config, color, shape, isDotted }: ChartSeries) => (
            <ComboboxItem
              key={config}
              value={series.find((entry) => entry.config === config)}
              className="font-mono"
            >
              <SeriesSwatch
                shape={shape}
                isDotted={isDotted}
                color={rgb(palette[color].fill)}
              />
              <span className="min-w-0 flex-1 break-words">{config}</span>
              <span className="text-muted">{rateOf(config)}</span>
            </ComboboxItem>
          )}
        </ComboboxList>
      </ComboboxContent>
    </Combobox>
  )
}
