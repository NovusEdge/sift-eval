import { Plus, X } from "lucide-react"
import { type RefObject, useMemo, useRef, useState } from "react"

import { Skeleton } from "@/components/fabricui/skeleton"
import { SymbolButton } from "@/components/sift/SymbolButton"
import { Button } from "@/components/ui/button"
import { fetchSummary, fetchTrials, type TrialListItem } from "@/lib/api"
import { startTimeRange } from "@/lib/data/dateRange"
import { noTrialsMessage } from "@/lib/data/noTrialsMessage"
import { useFilters } from "@/lib/filters"
import { combineAnswers, useApi } from "@/lib/useApi"
import { useEvalData } from "@/shell/evalData"
import { ScreenFrame } from "@/shell/ScreenFrame"

import { freePlace } from "./dashboards/arrange"
import { ChartBuilder } from "./dashboards/ChartBuilder"
import { agentLabels } from "./dashboards/chartData"
import type { DashboardData } from "./dashboards/ChartView"
import { DashboardGrid, GAP, ROW_HEIGHT } from "./dashboards/DashboardGrid"
import { DashboardsDialog } from "./dashboards/DashboardsDialog"
import { tileTitle } from "./dashboards/DashboardTile"
import {
  type Dashboard,
  type Dashboards as SavedDashboards,
  type DashboardTile,
  defaultTiles,
  freshId,
  newTileSize,
  type TileContent,
  useDashboards,
} from "./dashboards/savedDashboards"
import {
  coveredConfigs,
  NO_SCOPE,
  type Scope,
  shownTiles,
  withShownTiles,
} from "./dashboards/scope"
import { ScopeControl } from "./dashboards/ScopeControl"
import { fromTemplate, type TemplateChoice } from "./dashboards/templates"
import { useConfigFigures } from "./overview/useConfigFigures"

export function Dashboards() {
  const { summary, trials: evalTrials } = useEvalData()
  const { data, error, loading } = combineAnswers(
    summary,
    evalTrials,
    ...useFilteredData()
  )
  const configs = useMemo(
    () => configsOf(evalTrials.data ?? []),
    [evalTrials.data]
  )
  const defaults = useMemo(() => defaultTiles(configs), [configs])
  const { saved, save } = useDashboards(summary.data?.suite ?? null, defaults)
  const { selectedId, dashboards } = saved
  const selected = dashboards.find(({ id }) => id === selectedId)!
  const scope = selected.scope ?? NO_SCOPE
  const covered = useMemo(
    () => coveredConfigs(selected.scope ?? NO_SCOPE, configs),
    [selected.scope, configs]
  )
  const tiles = useMemo(
    () => shownTiles(selected, covered),
    [selected, covered]
  )
  const [notice, setNotice] = useState<Notice | null>(null)
  const [isListOpen, setIsListOpen] = useState(false)

  /** Saves, and says what happened. `isUndoable` where the change loses something. */
  function change(next: SavedDashboards, text = "", isUndoable = false) {
    const isSaved = save(next)
    setNotice({ text, isSaved, undoTo: isUndoable ? saved : null })
  }
  const withSelected = (changes: Partial<Dashboard>): SavedDashboards => ({
    selectedId,
    dashboards: dashboards.map((dashboard) =>
      dashboard.id === selectedId ? { ...dashboard, ...changes } : dashboard
    ),
  })

  function addDashboard(choice: TemplateChoice, name: string) {
    const id = freshId("dashboard", dashboards)
    const context = { configs, count: dashboards.length }
    const added = { id, ...fromTemplate(choice, context), name }
    change({ selectedId: id, dashboards: [...dashboards, added] })
  }
  function changeScope(next: Scope) {
    const isEveryConfig =
      !next.match && next.leftOut.length === 0 && next.included.length === 0
    change(withSelected({ scope: isEveryConfig ? undefined : next }))
  }
  function renameDashboard(renamed: string, name: string) {
    change({
      selectedId,
      dashboards: dashboards.map((dashboard) =>
        dashboard.id === renamed ? { ...dashboard, name } : dashboard
      ),
    })
  }
  function deleteDashboard(deleted: string) {
    const { name } = dashboards.find(({ id }) => id === deleted)!
    const others = dashboards.filter(({ id }) => id !== deleted)
    const next = {
      selectedId: deleted === selectedId ? others[0].id : selectedId,
      dashboards: others,
    }
    change(next, `Deleted ${name}`, true)
  }

  return (
    <>
      <ScreenFrame
        // Which dashboards there are is known only once the eval's name is.
        title={summary.data ? selected.name : "Dashboards"}
        loading={loading && <DashboardSkeleton tiles={tiles} />}
        error={error}
        data={data}
        empty={data && noTrialsMessage(data[1], data[2])}
        // Before the eval's trials are here, saving would store a default without its configs.
        actions={
          summary.data &&
          evalTrials.data && (
            <DashboardsDialog
              open={isListOpen}
              onOpenChange={setIsListOpen}
              saved={saved}
              configs={configs}
              onSelect={(id) => change({ selectedId: id, dashboards })}
              onCreate={addDashboard}
              onRename={renameDashboard}
              onReset={() =>
                change(
                  withSelected({ tiles: defaults, scopeTiles: undefined }),
                  `Reset ${selected.name}`,
                  true
                )
              }
              onDelete={deleteDashboard}
            />
          )
        }
        titleAside={
          summary.data &&
          evalTrials.data && (
            <ScopeControl
              key={selectedId}
              scope={scope}
              configs={configs}
              onChange={changeScope}
            />
          )
        }
      >
        {data &&
          (covered.length === 0 ? (
            <p className="m-auto max-w-lg text-center text-muted">
              This dashboard covers no config.
            </p>
          ) : (
            <DashboardBoard
              key={selectedId}
              tiles={tiles}
              savedTiles={selected.tiles}
              covered={selected.scope ? covered : null}
              answers={data}
              onChange={(next, text, isUndoable) =>
                change(
                  withSelected(withShownTiles(selected, covered, next)),
                  text,
                  isUndoable
                )
              }
            />
          ))}
      </ScreenFrame>
      {/* Outside the frame, which draws no children when the filters match nothing. */}
      <NoticeBar
        notice={notice}
        takesFocus={!isListOpen}
        onUndo={(undoTo) => change(undoTo, "Undone")}
        onDismiss={() => setNotice(null)}
      />
    </>
  )
}

const configsOf = (trials: TrialListItem[]) =>
  [...new Set(trials.map(({ config_slug }) => config_slug))].sort()

/** The trials the filters select, and the counts by check over the filters a summary has. */
function useFilteredData() {
  const { filters } = useFilters()
  const { from, to, config, task, ...summaryFilters } = filters
  const forSummary = { ...summaryFilters, ...startTimeRange(from, to) }
  const forTrials = { ...forSummary, config, task }
  const options = { refetchOnFocus: true }
  return [
    useApi(() => fetchTrials(forTrials), [forTrials], options),
    useApi(() => fetchSummary(forSummary), [forSummary], options),
  ] as const
}

type Answers = readonly [
  DashboardData["summary"],
  TrialListItem[],
  TrialListItem[],
  DashboardData["filteredSummary"],
]

/** What the builder opens for: a new tile, or the chart of the tile with this id. */
type Building = { tileId: string | null; origin: Element | null }

function DashboardBoard({
  tiles,
  savedTiles,
  covered,
  answers,
  onChange,
}: {
  tiles: DashboardTile[]
  /** Those hidden by the scope too, whose ids are taken. */
  savedTiles: DashboardTile[]
  /** The configs in scope, or null where the dashboard has none. */
  covered: string[] | null
  answers: Answers
  onChange: (tiles: DashboardTile[], text: string, isUndoable?: boolean) => void
}) {
  const data = useDashboardData(answers, covered)
  const addRef = useRef<HTMLButtonElement>(null)
  const boardRef = useRef<HTMLDivElement>(null)
  const originRef = useRef<Element>(null)
  const [isBuilding, setIsBuilding] = useState(false)
  const [editedId, setEditedId] = useState<string | null>(null)
  const edited = tiles.find(({ id }) => id === editedId)

  function openBuilder({ tileId, origin }: Building) {
    originRef.current = origin
    setEditedId(tileId)
    setIsBuilding(true)
  }
  function saveTile(content: TileContent) {
    const title = tileTitle(content)
    if (edited) {
      const next = tiles.map((tile) =>
        tile === edited ? { ...tile, content } : tile
      )
      onChange(next, `Saved ${title}`)
      return
    }
    const size = newTileSize(content)
    const place = freePlace(tiles, size.w)
    const id = freshId("tile", [...tiles, ...savedTiles])
    const added = { id, ...place, ...size, content }
    onChange([...tiles, added], `Added ${title}`)
  }

  return (
    <div ref={boardRef} className="flex flex-col gap-4">
      <DashboardGrid
        tiles={tiles}
        data={data}
        onTilesChange={(next, { x, y, w, h, content }) =>
          onChange(
            next,
            `${tileTitle(content)} is at column ${x + 1}, row ${y + 1}, ${w} wide and ${h} high`
          )
        }
        onEdit={(tile) =>
          openBuilder({ tileId: tile.id, origin: tileElement(boardRef, tile) })
        }
        onRemove={(tile) =>
          onChange(
            tiles.filter((other) => other !== tile),
            `Removed ${tileTitle(tile.content)}`,
            true
          )
        }
      />
      <button
        ref={addRef}
        type="button"
        title="Add a tile"
        aria-label="Add a tile"
        onClick={() => openBuilder({ tileId: null, origin: addRef.current })}
        className="flex h-16 shrink-0 cursor-pointer items-center justify-center rounded-xl border border-dashed border-line text-muted outline-ring hover:bg-raised hover:text-text focus-visible:outline-2"
      >
        <Plus aria-hidden className="size-5" />
      </button>
      <ChartBuilder
        open={isBuilding}
        onOpenChange={setIsBuilding}
        originRef={originRef}
        editedChart={
          edited?.content.kind === "chart" ? edited.content.chart : null
        }
        data={data}
        onSave={saveTile}
      />
    </div>
  )
}

const tileElement = (
  board: RefObject<HTMLElement | null>,
  { id }: DashboardTile
) => board.current?.querySelector(`[data-tile="${CSS.escape(id)}"]`) ?? null

function useDashboardData(
  [summary, evalTrials, allTrials, allFiltered]: Answers,
  covered: string[] | null
): DashboardData {
  const { filters } = useFilters()
  const trials = useMemo(
    () =>
      covered
        ? allTrials.filter(({ config_slug }) => covered.includes(config_slug))
        : allTrials,
    [allTrials, covered]
  )
  // The counts by check are read from the summary's configs, not from the trials.
  const filteredSummary = useMemo(
    () =>
      covered
        ? {
            ...allFiltered,
            configs: Object.fromEntries(
              Object.entries(allFiltered.configs).filter(([config]) =>
                covered.includes(config)
              )
            ),
          }
        : allFiltered,
    [allFiltered, covered]
  )
  const configFigures = useConfigFigures({ summary, evalTrials, trials })
  const agentNames = useMemo(
    () => agentLabels(evalTrials, summary),
    [evalTrials, summary]
  )
  const evalConfigs = useMemo(() => configsOf(evalTrials), [evalTrials])
  const configs = covered ?? evalConfigs
  return {
    trials,
    summary,
    filteredSummary,
    filters,
    configs,
    agentNames,
    ...configFigures,
  }
}

type Notice = {
  /** Empty where the screen says enough. */
  text: string
  isSaved: boolean
  /** What Undo goes back to, where the change lost something. */
  undoTo: SavedDashboards | null
}

const NOT_SAVED =
  "Could not save: the browser refused. This change will be lost on reload."

/**
 * Says what a change did. It is shown when the change can be undone or was not saved, and
 * otherwise only read out.
 */
function NoticeBar({
  notice,
  takesFocus,
  onUndo,
  onDismiss,
}: {
  notice: Notice | null
  /** False while a dialog holds the focus. */
  takesFocus: boolean
  onUndo: (undoTo: SavedDashboards) => void
  onDismiss: () => void
}) {
  const undoTo = notice?.undoTo
  const isRefused = notice !== null && !notice.isSaved
  const isShown = undoTo || isRefused
  const barRef = useRef<HTMLDivElement>(null)
  // Both buttons go away when used, and focus would fall back to the top of the page.
  const keepFocus = () => barRef.current?.focus({ preventScroll: true })
  return (
    <div
      ref={barRef}
      tabIndex={-1}
      className={
        isShown
          ? "fixed bottom-6 left-1/2 z-40 w-max max-w-[80vw] -translate-x-1/2 outline-none"
          : // Its own place is below the frame, where it would make the page scroll.
            "sr-only top-0"
      }
    >
      <div className="flex items-center gap-3 rounded-xl border border-line bg-raised py-2 pr-2 pl-4 text-sm">
        <div role="status">
          {notice?.text && <p>{notice.text}</p>}
          {isRefused && <p>{NOT_SAVED}</p>}
        </div>
        {undoTo && (
          <Button
            variant="outline"
            size="sm"
            // The control that was used may be gone with what it removed.
            autoFocus={takesFocus}
            onClick={() => {
              keepFocus()
              onUndo(undoTo)
            }}
          >
            Undo
          </Button>
        )}
        {isShown && (
          <SymbolButton
            size="small"
            label="Dismiss"
            onClick={() => {
              keepFocus()
              onDismiss()
            }}
            children={<X />}
          />
        )}
      </div>
    </div>
  )
}

function DashboardSkeleton({ tiles }: { tiles: DashboardTile[] }) {
  return (
    <div
      className="grid grid-cols-12"
      style={{ gap: GAP, gridAutoRows: ROW_HEIGHT }}
    >
      {tiles.map(({ id, x, y, w, h }) => (
        <div
          key={id}
          style={{
            gridColumn: `${x + 1} / span ${w}`,
            gridRow: `${y + 1} / span ${h}`,
          }}
        >
          <Skeleton shape="block" height="100%" />
        </div>
      ))}
    </div>
  )
}
