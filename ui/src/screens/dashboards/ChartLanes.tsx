import { type ConfigDialogProps, Lanes } from "@/components/sift/charts/Lanes"
import type { Measure } from "@/components/sift/charts/measure"
import type { TrialListItem } from "@/lib/api"
import type { SeriesPoint } from "@/lib/data/series"
import { ConfigDialog } from "@/screens/overview/ConfigDialog"

import type { DashboardData } from "./ChartView"

/** A dashboard's line chart, as lanes over its own data. */
export function ChartLanes({
  data,
  ...lanes
}: {
  data: DashboardData
  name: string
  points: SeriesPoint[]
  measure: Measure
  /** Those of `data` in the time range that is shown. */
  trials: TrialListItem[]
  showsAll?: boolean
  onShowAll?: () => void
}) {
  const { series, summary, figures, currency } = data
  const renderConfigDialog = ({ config, ...dialog }: ConfigDialogProps) => {
    const own = figures.find((entry) => entry.config === config)
    return (
      own && (
        <ConfigDialog
          {...dialog}
          figures={own}
          trials={data.trials}
          summary={summary}
          series={series}
          currency={currency}
        />
      )
    )
  }
  return (
    <Lanes
      {...lanes}
      series={series}
      summary={summary}
      renderConfigDialog={renderConfigDialog}
    />
  )
}
