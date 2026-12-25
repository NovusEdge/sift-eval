import { Maximize2 } from "lucide-react"
import { type ReactNode, useMemo, useRef, useState } from "react"

import { LineChartDialog } from "@/components/sift/LineChartDialog"
import { ConsistencyBars } from "@/components/sift/charts/ConsistencyBars"
import type { Filters } from "@/lib/filters"
import { leadSeries } from "@/components/sift/charts/leadSeries"
import { ExpandingTile } from "@/components/sift/ExpandingTile"
import { NothingToDraw } from "@/components/sift/NothingToDraw"
import { SymbolButton } from "@/components/sift/SymbolButton"
import { Tile } from "@/components/sift/Tile"
import { consistencyByConfig } from "@/lib/data/consistency"
import { navigate } from "@/lib/route"
import { ConfigDialog } from "@/screens/overview/ConfigDialog"
import { ConfigTile } from "@/screens/overview/ConfigTile"

import { hasValues, measureSeries } from "./chartData"
import { ChartLanes } from "./ChartLanes"
import {
  type ChartDefinition,
  chartTitle,
  type MeasureId,
} from "./chartDefinition"
import { ChartView, type DashboardData, measureIn } from "./ChartView"
import { RadarTile } from "./RadarTile"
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
  if (content.chart.type === "radar") {
    return <RadarTile title={chartTitle(content.chart)} {...props} />
  }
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
      trials={data.trials}
      actions={menu}
      // The counts by check come from the summary, not from the trials a range picks.
      hasRange={chart.grouping !== "check"}
      className="h-full"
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
      <ConfigTile figures={own} trials={trials} currency={currency} />
    </div>
  )
}

function ConsistencyTile({ data, menu }: TileProps) {
  return (
    <ExpandingTile
      title="Consistency"
      trials={data.trials}
      actions={menu}
      className="h-full"
      chartOf={(trials, { isExpanded, rangeFilter }) => (
        <ConsistencyChart
          trials={trials}
          series={data.series}
          isExpanded={isExpanded}
          rangeFilter={rangeFilter}
        />
      )}
    />
  )
}

function ConsistencyChart({
  trials,
  series,
  isExpanded,
  rangeFilter,
}: Pick<DashboardData, "trials" | "series"> & {
  isExpanded?: boolean
  rangeFilter?: Filters
}) {
  const rows = consistencyByConfig(trials)
  if (rows.length === 0) return <NothingToDraw>No graded trials</NothingToDraw>
  return (
    <ConsistencyBars
      rows={rows}
      trials={trials}
      show="passes"
      isExpanded={isExpanded}
      rangeFilter={rangeFilter}
      leadConfig={leadSeries(series)?.config}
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

function LineTile({
  chart,
  data,
  menu,
}: TileProps & { chart: ChartDefinition }) {
  const tileRef = useRef<HTMLElement>(null)
  const [isOpen, setIsOpen] = useState(false)
  const title = chartTitle(chart)
  const hasLines = useMemo(
    () => hasValues(measureSeries(data.trials, chart.measure)),
    [data.trials, chart.measure]
  )
  if (!hasLines) {
    return (
      <Tile title={title} actions={menu} className="h-full">
        <ChartView chart={chart} trials={data.trials} data={data} />
      </Tile>
    )
  }
  return (
    <Tile
      ref={tileRef}
      title={title}
      actions={menu}
      onExpand={() => setIsOpen(true)}
      className="h-full"
    >
      <ChartView
        chart={chart}
        trials={data.trials}
        data={data}
        onShowAll={() => setIsOpen(true)}
      />
      <MeasureDialog
        {...{ title, data, tileRef, isOpen, setIsOpen }}
        measureId={chart.measure}
      />
    </Tile>
  )
}

/** One config's figures, with the dialog a row of the Overview table opens. */
function ConfigFiguresTile({
  config,
  data,
  menu,
}: TileProps & { config: string }) {
  const tileRef = useRef<HTMLDivElement>(null)
  const [isOpen, setIsOpen] = useState(false)
  const own = data.figures.find((figures) => figures.config === config)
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
        trials={data.trials}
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
      <ConfigDialog
        open={isOpen}
        onOpenChange={setIsOpen}
        originRef={tileRef}
        figures={own}
        trials={data.trials}
        summary={data.summary}
        series={data.series}
        currency={data.currency}
      />
    </div>
  )
}

/** Any measure over batches at full size. */
function MeasureDialog({
  title,
  data,
  measureId,
  tileRef,
  isOpen,
  setIsOpen,
}: {
  title: string
  data: DashboardData
  measureId: MeasureId
  tileRef: React.RefObject<HTMLElement | null>
  isOpen: boolean
  setIsOpen: (isOpen: boolean) => void
}) {
  const { trials, series, currency } = data
  const points = useMemo(
    () => measureSeries(trials, measureId),
    [trials, measureId]
  )
  const measure = measureIn(measureId, currency)
  return (
    <LineChartDialog
      open={isOpen}
      onOpenChange={setIsOpen}
      originRef={tileRef}
      title={title}
      points={points}
      series={series}
      trials={trials}
      measure={measure}
      lanes={(shownPoints, shownTrials) => (
        <ChartLanes
          name={title}
          points={shownPoints}
          trials={shownTrials}
          measure={measure}
          data={data}
          showsAll
        />
      )}
      onPointClick={(config, index) =>
        navigate("/failures", {
          filters: { config, batch: points[index].batchId },
        })
      }
    />
  )
}
