import { type ReactNode, useRef, useState } from "react"

import { ChartDialog } from "@/components/sift/ChartDialog"
import { radarChoice } from "@/components/sift/charts/radarData"
import { RadarView } from "@/components/sift/charts/RadarView"
import {
  itemsInRange,
  rangeStartDay,
  type TimeRangeId,
} from "@/components/sift/charts/timeRange"
import { SeriesPicker } from "@/components/sift/SeriesPicker"
import { Tile } from "@/components/sift/Tile"
import { type Filters, useFilters } from "@/lib/filters"
import { navigate } from "@/lib/route"

import type { DashboardData } from "./ChartView"

const openTask = (task: string, rangeFilter: Filters = {}) =>
  navigate("/failures", { filters: { task, ...rangeFilter } })

/** The radar's tile, whose dialog also picks which configs are compared. */
export function RadarTile({
  title,
  data: { trials, series },
  menu,
}: {
  title: string
  data: DashboardData
  menu: ReactNode
}) {
  const { filters } = useFilters()
  const tileRef = useRef<HTMLElement>(null)
  const [isOpen, setIsOpen] = useState(false)
  const [rangeId, setRangeId] = useState<TimeRangeId>("all")
  const [picked, setPicked] = useState<string[] | null>(null)

  const tile = radarChoice(trials, series, null)
  const inRange = itemsInRange(trials, rangeId, (trial) => trial.started_at)
  const dialog = radarChoice(inRange, series, picked)
  const startDay = rangeStartDay(trials, rangeId, filters.from)

  const expand = () => {
    // The dialog opens on what the tile shows, whatever it was closed with.
    setRangeId("all")
    setPicked(null)
    setIsOpen(true)
  }
  return (
    <Tile
      ref={tileRef}
      title={title}
      actions={menu}
      onExpand={tile.drawable.length > 0 ? expand : undefined}
      className="h-full"
    >
      <RadarView trials={trials} {...tile} onTaskOpen={openTask} />
      <ChartDialog
        open={isOpen}
        onOpenChange={setIsOpen}
        originRef={tileRef}
        title={title}
        range={{ value: rangeId, onChange: setRangeId }}
        controls={
          <SeriesPicker
            series={dialog.drawable}
            picked={dialog.drawable.filter(({ config }) =>
              dialog.drawn.includes(config)
            )}
            onPick={setPicked}
            trials={inRange}
          />
        }
      >
        <RadarView
          trials={inRange}
          {...dialog}
          onTaskOpen={(task) =>
            openTask(task, startDay ? { from: startDay } : {})
          }
        />
      </ChartDialog>
    </Tile>
  )
}
