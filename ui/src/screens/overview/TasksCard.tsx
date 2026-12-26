import { ArrowRight } from "lucide-react"
import { useMemo, useRef, useState } from "react"

import type { ChartSeries } from "@/components/sift/charts/PassRateLine"
import { MIN_SPOKES } from "@/components/sift/charts/radarData"
import { formatPercent } from "@/components/sift/format"
import { NothingToDraw } from "@/components/sift/NothingToDraw"
import { Tile } from "@/components/sift/Tile"
import { Button } from "@/components/ui/button"
import type { Summary, TrialListItem } from "@/lib/api"
import { findFindings } from "@/lib/data/findings"
import { useFilters } from "@/lib/filters"
import { Link, navigate } from "@/lib/route"
import { useOverviewBatch } from "@/shell/useOverviewBatch"

import { CellFailures } from "./CellFailures"
import { ConfigDialog } from "./ConfigDialog"
import type { ConfigFigures } from "./figures"
import { TaskRings } from "./TaskRings"
import { passShares } from "./taskShares"

/** More configs than this open on request. */
const SHOWN_CONFIGS = 8

const CELL = "flex min-w-0 flex-col gap-1"
/** As high as it is wide, up to a height that a card shows whole. */
const CHART_BOX = "aspect-square max-h-80 w-full"

export function TasksCard({
  trials,
  summary,
  shownSummary,
  figures,
  series,
}: {
  trials: TrialListItem[]
  /** Over the whole eval, for a config's dialog. */
  summary: Summary
  /** Under the filters, for the findings and checks; null while it loads. */
  shownSummary: Summary | null
  figures: ConfigFigures[]
  series: ChartSeries[]
}) {
  const { config: pickedConfig, task } = useFilters().filters
  const { withShownBatch } = useOverviewBatch()
  const [isAll, setIsAll] = useState(false)
  // The config stays while its dialog is closed, for the closing animation.
  const [dialog, setDialog] = useState({ config: "", isOpen: false })
  const openedRef = useRef<HTMLElement>(null)

  const { tasks, byConfig, everySpokes, spokesOf } = useMemo(
    () => passShares(trials),
    [trials]
  )
  const ranked = useMemo(
    () =>
      [...figures].sort(
        (a, b) =>
          (b.passRate?.rate ?? -1) - (a.passRate?.rate ?? -1) ||
          a.config.localeCompare(b.config)
      ),
    [figures]
  )
  const findings = shownSummary
    ? findFindings(trials, shownSummary, { config: pickedConfig, task }).length
    : null
  const shown = isAll ? ranked : ranked.slice(0, SHOWN_CONFIGS)
  const opened = figures.find(({ config }) => config === dialog.config)
  const hasCharts = tasks.length >= MIN_SPOKES

  function openConfig(config: string, from: HTMLElement) {
    openedRef.current = from
    setDialog({ config, isOpen: true })
  }

  return (
    <Tile
      title="Tasks by config"
      actions={
        findings !== null && (
          <Link
            to="/failures"
            filters={withShownBatch({})}
            className="flex items-center gap-1 rounded-sm text-xs text-accent outline-ring focus-visible:outline-2"
          >
            {findings} {findings === 1 ? "finding" : "findings"}
            <ArrowRight aria-hidden className="size-3" />
          </Link>
        )
      }
    >
      <div className="flex h-full flex-col gap-2">
        {/* A readout can reach past the card, which must not scroll sideways. */}
        <div className="flex min-h-0 flex-1 flex-col items-start gap-3 overflow-x-hidden overflow-y-auto">
          <ul className="grid w-full grid-cols-[repeat(auto-fit,minmax(180px,1fr))] gap-x-3 gap-y-6">
            {/* One config's shares are its own chart. */}
            {figures.length > 1 && (
              <li className={CELL}>
                <p className="flex h-6 items-center font-mono text-xs">
                  all {figures.length} configs
                </p>
                <div className={CHART_BOX}>
                  {hasCharts && (
                    <TaskRings
                      namesWhenRoom
                      isShareOfConfigs
                      hasRingLabels
                      spokes={everySpokes}
                      label="all configs"
                      color="text"
                      detailOf={({ passed, graded }) =>
                        `${passed} of ${graded} configs pass`
                      }
                      onTaskOpen={(spoke) =>
                        navigate("/failures", {
                          filters: withShownBatch({ task: spoke }),
                        })
                      }
                    />
                  )}
                </div>
                <p className="text-center text-xs text-muted">
                  configs passing
                </p>
              </li>
            )}
            {shown.map(({ config, passRate }) => {
              const rate = passRate ? formatPercent(passRate.rate) : "?"
              const shares = byConfig.get(config)
              const isLead = series.some(
                (entry) => entry.config === config && entry.color === "accent"
              )
              return (
                <li key={config} className={CELL}>
                  <button
                    type="button"
                    title={config}
                    aria-haspopup="dialog"
                    aria-label={`${config}, pass rate ${rate}`}
                    onClick={(event) => openConfig(config, event.currentTarget)}
                    className="flex h-6 w-full cursor-pointer items-center gap-2 rounded-md text-left font-mono outline-ring hover:bg-raised focus-visible:outline-2"
                  >
                    <span className="min-w-0 flex-1 truncate text-xs">
                      {config}
                    </span>
                    <span className="text-base">{rate}</span>
                  </button>
                  <div
                    className={CHART_BOX}
                    // The dialog grows out of the chart that was clicked.
                    onClickCapture={(event) => {
                      openedRef.current = event.currentTarget
                    }}
                  >
                    {hasCharts && (
                      <TaskRings
                        namesWhenRoom
                        spokes={spokesOf(config)}
                        label={config}
                        color={isLead ? "accent" : "text"}
                        openHint="Open the config"
                        onTaskOpen={() => setDialog({ config, isOpen: true })}
                      />
                    )}
                  </div>
                  <CellFailures
                    config={config}
                    shares={shares}
                    summary={shownSummary}
                  />
                </li>
              )
            })}
          </ul>
          {!hasCharts && (
            <NothingToDraw>
              A task chart needs at least {MIN_SPOKES} graded tasks
            </NothingToDraw>
          )}
          {ranked.length > SHOWN_CONFIGS && (
            <Button
              variant="secondary"
              size="xs"
              className="shrink-0"
              aria-expanded={isAll}
              onClick={() => setIsAll(!isAll)}
            >
              {isAll
                ? `Show the first ${SHOWN_CONFIGS}`
                : `Show all ${ranked.length} configs`}
            </Button>
          )}
        </div>
        {hasCharts && (
          <p className="shrink-0 text-center text-xs text-muted">
            outer ring: passes every repeat · middle ring: only sometimes ·
            inner ring: never passes ·{" "}
            <span
              aria-hidden
              className="inline-block size-2 rounded-full border border-dashed border-muted"
            />{" "}
            not run
          </p>
        )}
      </div>
      {opened && (
        <ConfigDialog
          key={opened.config}
          open={dialog.isOpen}
          onOpenChange={(isOpen) =>
            setDialog({ config: opened.config, isOpen })
          }
          originRef={openedRef}
          figures={opened}
          trials={trials}
          summary={summary}
          series={series}
        />
      )}
    </Tile>
  )
}
