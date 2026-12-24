import { LineLegend } from "@/components/sift/LineLegend"
import { NothingToDraw } from "@/components/sift/NothingToDraw"
import type { TrialListItem } from "@/lib/api"
import { cn } from "@/lib/utils"

import type { ChartSeries } from "./PassRateLine"
import { MIN_SPOKES, radarSpokes } from "./radarData"
import { TaskRadar } from "./TaskRadar"

/** The radar with the names of its polygons and a note of what it could not draw. */
export function RadarView({
  trials,
  drawable,
  drawn,
  skipped,
  onTaskOpen,
}: {
  trials: TrialListItem[]
  /** Every config that could be drawn, in rank order, for the legend to count. */
  drawable: ChartSeries[]
  drawn: string[]
  /** Ranked above some of those drawn, and passed over for sharing too few tasks. */
  skipped: string[]
  onTaskOpen?: (task: string) => void
}) {
  const series = drawable.filter(({ config }) => drawn.includes(config))
  const others = drawable.filter(({ config }) => !drawn.includes(config))
  const { spokes, leftOut } = radarSpokes(
    trials,
    series.map(({ config }) => config)
  )
  if (drawable.length === 0) {
    return <NothingToDraw>No graded trials</NothingToDraw>
  }
  const hasRadar = spokes.length >= MIN_SPOKES
  // A tile can be resized to less than the circle and its task names need. A size query and
  // not a larger minimum tile, which would drop a saved tile that was changed into a radar.
  return (
    <div className="[container-type:size] h-full min-h-0">
      <p
        className={cn(
          "hidden h-full items-center justify-center text-center text-muted",
          "[@container(max-width:279px)]:flex"
        )}
      >
        Widen the tile to see the radar
      </p>
      <div
        className={cn(
          "flex h-full min-h-0 flex-col gap-2",
          "[@container(max-width:279px)]:hidden"
        )}
      >
        <LineLegend
          series={[...series, ...others]}
          limit={series.length}
          className={SHORT_HIDDEN}
        />
        <div className="min-h-0 flex-1">
          {hasRadar ? (
            <TaskRadar {...{ spokes, series, onTaskOpen }} />
          ) : // Nothing drawn and nothing passed over: the reader unticked them all.
          drawn.length === 0 && skipped.length === 0 ? (
            <NothingToDraw>No config picked</NothingToDraw>
          ) : (
            <NothingToDraw>
              A radar needs at least {MIN_SPOKES} tasks that every config shown
              ran
            </NothingToDraw>
          )}
        </div>
        {(skipped.length > 0 || (hasRadar && leftOut > 0)) && (
          <p className={cn("font-mono text-xs text-muted", SHORT_HIDDEN)}>
            {[
              hasRadar &&
                leftOut > 0 &&
                `${leftOut} ${leftOut === 1 ? "task" : "tasks"} left out: not graded for every config shown`,
              skipped.length > 0 &&
                `${skipped.join(", ")} not drawn: too few tasks in common`,
            ]
              .filter(Boolean)
              .join(". ")}
          </p>
        )}
      </div>
    </div>
  )
}

/** The readout on a spoke and the expanded chart still name what is hidden. */
const SHORT_HIDDEN = "[@container(max-height:239px)]:hidden"
