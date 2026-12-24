import { Maximize2 } from "lucide-react"
import { type ReactNode, useMemo, useRef, useState } from "react"

import { rgb, usePalette } from "@/components/dither-kit/palette"
import { ChartDialog } from "@/components/sift/ChartDialog"
import { ConsistencyBars } from "@/components/sift/charts/ConsistencyBars"
import type { ChartSeries } from "@/components/sift/charts/PassRateLine"
import {
  itemsInRange,
  type TimeRangeId,
} from "@/components/sift/charts/timeRange"
import { formatPercent } from "@/components/sift/format"
import { LineChartDialog } from "@/components/sift/LineChartDialog"
import { SymbolButton } from "@/components/sift/SymbolButton"
import { Tile } from "@/components/sift/Tile"
import type { TrialListItem } from "@/lib/api"
import { consistencyByConfig } from "@/lib/data/consistency"
import type { Filters } from "@/lib/filters"
import { navigate } from "@/lib/route"
import { cn } from "@/lib/utils"
import { ConfigTile } from "@/screens/overview/ConfigTile"
import { rangeStartDay } from "@/screens/overview/figures"

import { measureSeries } from "./chartData"
import {
  type ChartDefinition,
  chartTitle,
  type MeasureId,
} from "./chartDefinition"
import {
  ChartView,
  type DashboardData,
  measureIn,
  NothingToDraw,
} from "./ChartView"
import type { TileContent } from "./savedDashboards"

type TileProps = {
  data: DashboardData
  /** The tile's own menu. */
  menu: ReactNode
}

export function tileTitle(content: TileContent): string {
  if (content.kind === "chart") return chartTitle(content.chart)
  return content.kind === "config" ? content.config : "Consistency"
}

export function DashboardTile({
  content,
  ...props
}: TileProps & { content: TileContent }) {
  if (content.kind === "config") {
    return <ConfigFiguresTile config={content.config} {...props} />
  }
  if (content.kind === "consistency") return <ConsistencyTile {...props} />
  return content.chart.type === "line" ? (
    <LineTile chart={content.chart} {...props} />
  ) : (
    <ChartTile chart={content.chart} {...props} />
  )
}

function ChartTile({
  chart,
  data,
  menu,
}: TileProps & { chart: ChartDefinition }) {
  return (
    <ExpandingTile
      title={chartTitle(chart)}
      data={data}
      menu={menu}
      // The counts by check have no dates.
      hasRange={chart.grouping !== "check"}
      chartOf={(trials, view) => (
        <ChartView {...{ chart, trials, data }} {...view} />
      )}
    />
  )
}

/** What a tile shows, without its frame and controls. */
export function TilePreview({
  content,
  data,
}: {
  content: TileContent
  data: DashboardData
}) {
  const { trials, series, figures, currency } = data
  if (content.kind === "chart") {
    return <ChartView chart={content.chart} trials={trials} data={data} />
  }
  if (content.kind === "consistency") {
    return <ConsistencyChart trials={trials} series={series} />
  }
  const own = figures.find(({ config }) => config === content.config)
  if (!own) return <NoConfigTrials config={content.config} data={data} />
  return (
    <div className="flex h-full flex-col justify-center">
      <ConfigTile figures={own} currency={currency} />
    </div>
  )
}

function ConsistencyTile({ data, menu }: TileProps) {
  return (
    <ExpandingTile
      title="Consistency"
      data={data}
      menu={menu}
      hasRange
      chartOf={(trials) => (
        <ConsistencyChart trials={trials} series={data.series} />
      )}
    />
  )
}

function ConsistencyChart({
  trials,
  series,
}: Pick<DashboardData, "trials" | "series">) {
  const rows = consistencyByConfig(trials)
  if (rows.length === 0) return <NothingToDraw>No graded trials</NothingToDraw>
  return (
    <ConsistencyBars
      rows={rows}
      show="passes"
      leadConfig={leadOf(series)?.config}
    />
  )
}

function NoConfigTrials({
  config,
  data,
}: {
  config: string
  data: DashboardData
}) {
  return (
    <NothingToDraw>
      {data.configs.includes(config)
        ? "No trials match these filters"
        : "No trials of this config"}
    </NothingToDraw>
  )
}

/** The tile shows every trial, its dialog those in the chosen time range. */
function ExpandingTile({
  title,
  data: { trials, filters },
  menu,
  hasRange,
  chartOf,
}: TileProps & {
  title: string
  hasRange: boolean
  chartOf: (
    trials: TrialListItem[],
    view: { isExpanded: boolean; rangeFilter: Filters }
  ) => ReactNode
}) {
  const tileRef = useRef<HTMLElement>(null)
  const [isOpen, setIsOpen] = useState(false)
  const [rangeId, setRangeId] = useState<TimeRangeId>("all")
  const from = rangeStartDay(trials, rangeId, filters.from)
  return (
    <Tile
      ref={tileRef}
      title={title}
      actions={menu}
      onExpand={() => setIsOpen(true)}
      className="h-full"
    >
      {chartOf(trials, { isExpanded: false, rangeFilter: {} })}
      <ChartDialog
        open={isOpen}
        onOpenChange={setIsOpen}
        originRef={tileRef}
        title={title}
        range={hasRange ? { value: rangeId, onChange: setRangeId } : undefined}
      >
        {chartOf(
          itemsInRange(trials, rangeId, (trial) => trial.started_at),
          { isExpanded: true, rangeFilter: from ? { from } : {} }
        )}
      </ChartDialog>
    </Tile>
  )
}

function LineTile({
  chart,
  data,
  menu,
}: TileProps & { chart: ChartDefinition }) {
  const tileRef = useRef<HTMLElement>(null)
  const [isOpen, setIsOpen] = useState(false)
  const title = chartTitle(chart)
  return (
    <Tile
      ref={tileRef}
      title={title}
      actions={
        <>
          <div className="hidden max-w-3/5 @md:block">
            <LineLegend series={data.series} />
          </div>
          {menu}
        </>
      }
      onExpand={() => setIsOpen(true)}
      className="@container h-full"
    >
      <div className="flex h-full flex-col gap-3">
        {/* In the header of a narrow tile the legend would leave no room for the title. */}
        <div className="@md:hidden">
          <LineLegend series={data.series} />
        </div>
        <div className="min-h-0 flex-1">
          <ChartView chart={chart} trials={data.trials} data={data} />
        </div>
      </div>
      <BatchesDialog
        {...{ title, data, tileRef, isOpen, setIsOpen }}
        measureId={chart.measure}
        series={data.series}
      />
    </Tile>
  )
}

/** Overview's tile for one config; its dialog draws that config's pass rate over batches. */
function ConfigFiguresTile({
  config,
  data,
  menu,
}: TileProps & { config: string }) {
  const tileRef = useRef<HTMLDivElement>(null)
  const [isOpen, setIsOpen] = useState(false)
  const own = data.figures.find((figures) => figures.config === config)
  const series = useMemo(
    () => data.series.filter((entry) => entry.config === config),
    [data.series, config]
  )
  if (!own) {
    return (
      <Tile title={config} isName actions={menu} className="h-full">
        <NoConfigTrials config={config} data={data} />
      </Tile>
    )
  }
  return (
    <div ref={tileRef} className="relative h-full">
      {/* ConfigTile has no place for controls of ours, so they get a column beside it. */}
      <ConfigTile
        figures={own}
        currency={data.currency}
        className="h-full gap-1 py-3 pr-14 pl-6"
      />
      <div className="absolute top-3 right-4 flex flex-col gap-2">
        {menu}
        <SymbolButton
          size="small"
          label={`Expand ${config}`}
          onClick={() => setIsOpen(true)}
        >
          <Maximize2 />
        </SymbolButton>
      </div>
      <BatchesDialog
        {...{ data, tileRef, isOpen, setIsOpen, series }}
        title={`Pass rate of ${config}`}
        measureId="pass-rate"
      />
    </div>
  )
}

function BatchesDialog({
  title,
  data: { trials, figures, currency },
  series,
  measureId,
  tileRef,
  isOpen,
  setIsOpen,
}: {
  title: string
  data: DashboardData
  series: ChartSeries[]
  measureId: MeasureId
  tileRef: React.RefObject<HTMLElement | null>
  isOpen: boolean
  setIsOpen: (isOpen: boolean) => void
}) {
  const points = useMemo(
    () => measureSeries(trials, measureId),
    [trials, measureId]
  )
  const lead = leadOf(series) ?? series.at(0)
  const previousRate = figures.find(({ config }) => config === lead?.config)
    ?.lastBatch?.previousRate
  const reference = useMemo(
    () =>
      measureId !== "pass-rate" || !lead || previousRate === undefined
        ? undefined
        : {
            rate: previousRate,
            label: `${lead.config}, previous batch ${formatPercent(previousRate)}`,
          },
    [measureId, lead, previousRate]
  )
  return (
    <LineChartDialog
      open={isOpen}
      onOpenChange={setIsOpen}
      originRef={tileRef}
      title={title}
      points={points}
      series={series}
      measure={measureIn(measureId, currency)}
      reference={reference}
      onPointClick={(config, index) =>
        navigate("/failures", {
          filters: { config, batch: points[index].batchId },
        })
      }
    />
  )
}

const leadOf = (series: ChartSeries[]) =>
  series.find(({ color }) => color === "accent")

function LineLegend({ series }: { series: ChartSeries[] }) {
  const palette = usePalette()
  return (
    <ul className="flex flex-wrap gap-x-5 gap-y-1 font-mono text-xs text-muted @md:justify-end">
      {series.map(({ config, color, isDotted }) => (
        <li key={config} className="flex items-center gap-1.5">
          <span
            className={cn("w-3 border-t-2", isDotted && "border-dotted")}
            style={{ borderColor: rgb(palette[color].fill) }}
          />
          {config}
        </li>
      ))}
    </ul>
  )
}
