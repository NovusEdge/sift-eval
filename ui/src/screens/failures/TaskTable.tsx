import { Tooltip } from "@base-ui/react/tooltip"
import {
  type KeyboardEvent,
  useCallback,
  useId,
  useMemo,
  useState,
} from "react"
import { flushSync } from "react-dom"

import {
  nextMarkByPosition,
  useMarkNavigation,
} from "@/components/sift/charts/useMarkNavigation"
import { AgentLogo } from "@/components/sift/ModelName"
import { modelParts } from "@/components/sift/modelProvider"
import { Pager } from "@/components/sift/Pager"
import { pageBounds } from "@/components/sift/paging"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { pickable } from "@/composer/pickable"
import { countPick, trialsPick } from "@/composer/picks"
import type { TrialListItem } from "@/lib/api"
import { distinctAgents } from "@/lib/data/agents"
import { failuresGrid, type GridCell, runOrder } from "@/lib/data/grid"
import { isGraded } from "@/lib/data/passRate"
import {
  cellKey,
  type PlannedCell,
  plannedCells,
  plannedText,
  withPlannedConfigs,
} from "@/lib/data/plannedCells"
import type { Filters } from "@/lib/filterQuery"
import { useFilters } from "@/lib/filters"
import { navigate, trialPath, useSearch } from "@/lib/route"
import { cn } from "@/lib/utils"
import { useEvalData } from "@/shell/evalData"
import { PRESENCE_BOX } from "@/shell/presence"
import { useRuns } from "@/shell/runs"
import { useOverviewBatch } from "@/shell/useOverviewBatch"

import {
  columnLayout,
  configOrder,
  headNames,
  headSubjects,
  SPARE_WIDTH,
} from "./taskTableColumns"

type Config = {
  slug: string
  /** What the column head prints, cut to length: the model's name, or the config's. */
  label: string
  program: string | null
  model: string | null
  failed: number
}

/** A place the arrow keys can go: its `data-mark-id` and its config's column over all pages. */
type Mark = { id: string; column: number }

/**
 * Tasks against configs, worst task first: passed over graded trials of each cell. Configs that
 * do not fit the width are on further pages. The heads are one tab stop and the cells another,
 * and the arrow keys, Home and End move through them and across pages. A cell that a running
 * batch still works on has a mark.
 */
export function TaskTable({ trials }: { trials: TrialListItem[] }) {
  const search = useSearch()
  // The batch goes along to a trial, or the trial's previous and next walk every batch.
  const trialFilters = useOverviewBatch().withShownBatch({})
  const planned = usePlannedCells(trials)
  const { rows } = useMemo(
    () => failuresGrid(trials, [...planned.values()]),
    [trials, planned]
  )
  const configs = useConfigs(trials, planned)
  const [measure, width] = useWidth()
  const { task, column, count } = columnLayout(width, longestCell(rows))
  const paged = useConfigPage(configs.length, count)
  const shown = configs.slice(paged.start, paged.end)
  const cellsOf = (cells: GridCell[], of: Config[]) =>
    of.map((config) => cells.find((cell) => cell.config === config.slug)!)

  const plannedOf = (task: string, cell: GridCell) =>
    planned.get(cellKey(task, cell.config))
  const isFocusable = (task: string, cell: GridCell) =>
    cell.trials.length > 0 || plannedOf(task, cell) !== undefined
  const isMarkDrawn = rows.some((row) =>
    cellsOf(row.cells, shown).some((cell) => plannedOf(row.task, cell))
  )

  const heads = useMarkNavigation(
    shown.map(({ slug }) => headId(slug)),
    nextMarkByPosition
  )
  const cells = useMarkNavigation(
    rows.flatMap((row) =>
      cellsOf(row.cells, shown)
        .filter((cell) => isFocusable(row.task, cell))
        .map((cell) => cellKey(row.task, cell.config))
    ),
    nextMarkByPosition
  )

  /** A key that leads to a config of another page turns to it first. */
  function walk(
    event: KeyboardEvent<HTMLElement>,
    lines: Mark[][],
    onPage: (event: KeyboardEvent<HTMLElement>) => void
  ) {
    const { key, currentTarget, target } = event
    if (event.altKey || event.ctrlKey || event.metaKey) return
    const id = (target as Element).closest<HTMLElement>("[data-mark-id]")
      ?.dataset.markId
    const line = lines.find((marks) => marks.some((mark) => mark.id === id))
    if (!line) return
    const at = line.findIndex((mark) => mark.id === id)
    const next = {
      ArrowLeft: line[at - 1],
      ArrowRight: line[at + 1],
      Home: line[0],
      End: line.at(-1),
    }[key]
    const isOnPage =
      !next || (next.column >= paged.start && next.column < paged.end)
    if (isOnPage) return onPage(event)
    event.preventDefault()
    const section = currentTarget.closest("section")!
    flushSync(() => paged.goTo(Math.floor(next.column / paged.size) + 1))
    section
      .querySelector<HTMLElement>(
        `[data-mark-id="${CSS.escape(next.id)}"] [tabindex]`
      )
      ?.focus()
  }

  const headLines = () => [
    configs.map(({ slug }, at) => ({ id: headId(slug), column: at })),
  ]
  const cellLines = () =>
    rows.map((row) =>
      cellsOf(row.cells, configs).flatMap((cell, at) =>
        isFocusable(row.task, cell)
          ? [{ id: cellKey(row.task, cell.config), column: at }]
          : []
      )
    )

  return (
    <section
      aria-label="By task"
      className="min-w-0 rounded-xl border border-line bg-surface px-6 py-4 text-sm"
    >
      <div ref={measure}>
        <Tooltip.Provider delay={200}>
          <Table
            className="table-fixed"
            style={{ width: task + shown.length * column + SPARE_WIDTH }}
          >
            <colgroup>
              <col style={{ width: task }} />
              {shown.map(({ slug }) => (
                <col key={slug} style={{ width: column }} />
              ))}
              <col style={{ width: SPARE_WIDTH }} />
            </colgroup>
            <TableHeader
              onFocus={heads.navigationProps.onFocus}
              onKeyDown={(event) =>
                walk(event, headLines(), heads.navigationProps.onKeyDown)
              }
            >
              <TableRow
                data-mark-row
                className="border-line hover:bg-transparent"
              >
                <TableHead
                  scope="col"
                  className="h-36 pb-2 pl-0 align-bottom font-normal whitespace-normal text-muted"
                >
                  By task · passed / graded
                </TableHead>
                {shown.map((config) => (
                  <TableHead
                    key={config.slug}
                    scope="col"
                    data-mark-id={headId(config.slug)}
                    {...pickable(`config:${config.slug}`, () =>
                      countPick("config", config.slug, {
                        failed: config.failed,
                      })
                    )}
                    className="h-36 px-0 align-bottom font-normal"
                  >
                    <ConfigHead
                      config={config}
                      tabIndex={heads.tabIndexOf(headId(config.slug))}
                    />
                  </TableHead>
                ))}
                <TableHead aria-hidden className="px-0" />
              </TableRow>
            </TableHeader>
            <TableBody
              onFocus={cells.navigationProps.onFocus}
              onKeyDown={(event) =>
                walk(event, cellLines(), cells.navigationProps.onKeyDown)
              }
            >
              {rows.map((row) => (
                <TableRow
                  key={row.task}
                  data-mark-row
                  {...pickable(`task:${row.task}`, () =>
                    countPick("task", row.task)
                  )}
                  className="h-8 border-line hover:bg-transparent"
                >
                  <TableHead
                    scope="row"
                    className="h-8 pr-2 pl-0 font-mono font-normal wrap-anywhere whitespace-normal"
                  >
                    {row.task}
                  </TableHead>
                  {cellsOf(row.cells, shown).map((cell) => {
                    const id = cellKey(row.task, cell.config)
                    const hasFocus = isFocusable(row.task, cell)
                    return (
                      <TableCell
                        key={cell.config}
                        data-mark-id={hasFocus ? id : undefined}
                        {...(cell.trials.length > 0 &&
                          // The same cell has other trials under other filters.
                          pickable(
                            `cell:${row.task}/${cell.config}${search}`,
                            () => trialsPick(cell.trials)
                          ))}
                        className="px-0 py-0 text-center font-mono text-xs"
                      >
                        <Cell
                          task={row.task}
                          cell={cell}
                          planned={plannedOf(row.task, cell)}
                          tabIndex={hasFocus ? cells.tabIndexOf(id) : -1}
                          trialFilters={trialFilters}
                        />
                      </TableCell>
                    )
                  })}
                  <TableCell className="px-0" />
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </Tooltip.Provider>
      </div>
      {isMarkDrawn && <MarkLegend />}
      <Pager paged={paged} unit="configs" className="pt-3" />
    </section>
  )
}

/** The cells a running batch still works on, by `cellKey`. */
function usePlannedCells(
  trials: TrialListItem[]
): ReadonlyMap<string, PlannedCell> {
  const { batches } = useRuns()
  const { filters } = useFilters()
  return useMemo(
    () =>
      new Map(
        plannedCells(batches, trials, filters).map((cell) => [
          cellKey(cell.task, cell.config),
          cell,
        ])
      ),
    [batches, trials, filters]
  )
}

/**
 * Each config in column order, with the agent of its newest trial. A config that is only
 * planned has the agent of its newest trial outside the filters, if it has one.
 */
function useConfigs(
  trials: TrialListItem[],
  planned: ReadonlyMap<string, PlannedCell>
): Config[] {
  const {
    summary: { data: summary },
    trials: { data: evalTrials },
  } = useEvalData()
  return useMemo(() => {
    const slugs = withPlannedConfigs(configOrder(trials), [...planned.values()])
    const configs = slugs.map((slug) => {
      const own = trials.filter((trial) => trial.config_slug === slug)
      const known =
        own.length > 0
          ? own
          : (evalTrials ?? []).filter((trial) => trial.config_slug === slug)
      const newest = known.toSorted((a, b) =>
        runOrder(a) > runOrder(b) ? -1 : 1
      )[0]
      const agent =
        summary && newest ? distinctAgents([newest], summary)[0] : undefined
      return {
        slug,
        program: agent?.program ?? null,
        model: agent?.model ?? null,
        failed: own.filter((trial) => trial.verdict === "fail").length,
      }
    })
    const labels = headNames(headSubjects(configs))
    return configs.map((config, at) => ({ ...config, label: labels[at] }))
  }, [trials, planned, summary, evalTrials])
}

/** The width of an element, 0 until it is measured. */
function useWidth() {
  const [width, setWidth] = useState(0)
  const ref = useCallback((node: HTMLElement | null) => {
    if (!node) return
    // Read before the first paint, so that the columns are not seen to jump.
    setWidth(node.clientWidth)
    const observer = new ResizeObserver(([entry]) =>
      setWidth(entry.contentRect.width)
    )
    observer.observe(node)
    return () => observer.disconnect()
  }, [])
  return [ref, width] as const
}

/**
 * The page of columns, as `Pager` takes it: the width sets its size. It is kept on the history
 * entry, or Back from a trial would return the focus to a cell of the first page.
 */
function useConfigPage(total: number, size: number) {
  const [wanted, setWanted] = useState<number>(
    () => history.state?.configPage ?? 1
  )
  return {
    ...pageBounds(total, wanted, size),
    size,
    sizes: [size],
    total,
    goTo(page: number) {
      history.replaceState({ ...history.state, configPage: page }, "")
      setWanted(page)
    },
    resize: () => {},
  }
}

const headId = (slug: string) => `head:${slug}`

function longestCell(rows: { cells: GridCell[] }[]): number {
  return Math.max(
    0,
    ...rows.flatMap(({ cells }) =>
      cells.map((cell) => (cell.trials.length > 0 ? cellText(cell).length : 0))
    )
  )
}

/** "?" where none of the trials has a verdict. */
function cellText({ trials, passed }: GridCell): string {
  const graded = trials.filter(isGraded).length
  return graded === 0 ? "?" : `${passed}/${graded}`
}

/** A config's name slanted over its maker's mark and failed trials, with the rest in a tooltip. */
function ConfigHead({
  config: { slug, label, program, model, failed },
  tabIndex,
}: {
  config: Config
  tabIndex: number
}) {
  const failedId = useId()
  const maker = model ? modelParts(model).maker : null
  return (
    <Tooltip.Root>
      <Tooltip.Trigger
        tabIndex={tabIndex}
        aria-label={slug}
        aria-describedby={failed > 0 ? failedId : undefined}
        className="group relative flex h-36 w-full cursor-default flex-col items-center justify-end gap-1 rounded-sm pb-1 font-mono text-xs outline-ring focus-visible:outline-2 focus-visible:-outline-offset-2"
      >
        {/* Above the next column's head, which the name leans over and would take its pointer. */}
        <span className="absolute bottom-12 left-1/2 z-10 origin-bottom-left -rotate-[62deg] leading-none whitespace-nowrap group-hover:text-accent group-focus-visible:text-accent">
          {label}
        </span>
        {/* What an agent's frame goes round: the slanted name reaches out of any box. */}
        <span
          {...{ [PRESENCE_BOX]: true }}
          className="flex flex-col items-center gap-1 px-1"
        >
          <AgentLogo
            program={program}
            model={model}
            fallback={
              <span className="inline-flex size-4 items-center justify-center rounded-sm border border-line text-muted">
                {maker?.[0] ?? "?"}
              </span>
            }
          />
          <span id={failedId} className="min-h-4 text-fail">
            {failed > 0 && (
              <>
                {failed}
                <span className="sr-only"> failed</span>
              </>
            )}
          </span>
        </span>
      </Tooltip.Trigger>
      <Tooltip.Portal>
        <Tooltip.Positioner side="top" sideOffset={4} className="z-50">
          <Tooltip.Popup className="max-w-xs rounded-md border border-line bg-raised px-2 py-1 text-xs text-text">
            <p className="font-mono wrap-anywhere">{slug}</p>
            <dl className="grid grid-cols-[auto_1fr] gap-x-2">
              <dt className="text-muted">Model</dt>
              <dd className="font-mono wrap-anywhere">{model ?? "?"}</dd>
              {program && (
                <>
                  <dt className="text-muted">Agent</dt>
                  <dd className="font-mono">{program}</dd>
                </>
              )}
              <dt className="text-muted">Failed</dt>
              <dd className="font-mono">{failed}</dd>
            </dl>
          </Tooltip.Popup>
        </Tooltip.Positioner>
      </Tooltip.Portal>
    </Tooltip.Root>
  )
}

/** Opens the cell's first trial that did not pass, or its first when all of them did. */
function Cell({
  task,
  cell,
  planned,
  tabIndex,
  trialFilters,
}: {
  task: string
  cell: GridCell
  planned: PlannedCell | undefined
  tabIndex: number
  trialFilters: Filters
}) {
  const { config, trials, passed } = cell
  const still = plannedText(planned)
  const mark = planned && <RunMark isRunning={planned.running > 0} />
  if (trials.length === 0) {
    if (!planned) return null
    return (
      <span
        ref={keepFocusOnResult}
        role="img"
        tabIndex={tabIndex}
        title={still}
        aria-label={`${task}, ${config}: ${still}`}
        className="inline-flex rounded-sm p-1 outline-ring focus-visible:outline-2"
      >
        {mark}
      </span>
    )
  }
  const graded = trials.filter(isGraded).length
  const toOpen = trials.find((trial) => trial.verdict !== "pass") ?? trials[0]
  const result =
    graded === 0
      ? `no verdict on ${trials.length}`
      : `${passed} of ${graded} passed`
  const meaning = still ? `${result}, ${still}` : result
  return (
    <button
      type="button"
      tabIndex={tabIndex}
      title={meaning}
      aria-label={`${task}, ${config}: ${meaning}`}
      onClick={() =>
        navigate(trialPath(task, config, toOpen.trial_id), {
          filters: trialFilters,
        })
      }
      className={cn(
        // Under the figure: beside it, in a 36px column, it reads as the next cell's.
        "inline-flex cursor-pointer flex-col items-center rounded-sm px-0.5 py-px outline-ring hover:bg-raised focus-visible:outline-2",
        graded === 0 && "text-muted"
      )}
    >
      {cellText(cell)}
      {mark}
    </button>
  )
}

/** The first result turns a waiting cell's mark into a button, and the focus goes with it. */
function keepFocusOnResult(mark: HTMLElement | null) {
  const cell = mark?.parentElement
  return () => {
    if (document.activeElement !== mark) return
    queueMicrotask(() => cell?.querySelector("button")?.focus())
  }
}

/**
 * A square filled with the accent for a running trial, hollow and dashed for one still to
 * start. At this size an outline in another colour does not tell the two apart.
 */
function RunMark({ isRunning }: { isRunning: boolean }) {
  return (
    <span
      aria-hidden
      className={cn(
        "inline-block size-2 shrink-0 border",
        isRunning
          ? "border-primary bg-primary motion-safe:animate-pulse"
          : "border-dashed border-muted"
      )}
    />
  )
}

function MarkLegend() {
  return (
    <ul className="flex gap-4 pt-3 text-xs text-muted">
      <li className="flex items-center gap-1.5">
        <RunMark isRunning />
        running
      </li>
      <li className="flex items-center gap-1.5">
        <RunMark isRunning={false} />
        waiting
      </li>
    </ul>
  )
}
