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
import { navigate, trialPath, useSearch } from "@/lib/route"
import { cn } from "@/lib/utils"
import { useEvalData } from "@/shell/evalData"

import {
  columnLayout,
  configOrder,
  headNames,
  SPARE_WIDTH,
} from "./taskTableColumns"

type Config = {
  slug: string
  /** What the column head prints, cut to length. */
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
 * and the arrow keys, Home and End move through them and across pages.
 */
export function TaskTable({ trials }: { trials: TrialListItem[] }) {
  const { rows } = useMemo(() => failuresGrid(trials), [trials])
  const search = useSearch()
  const configs = useConfigs(trials)
  const [measure, width] = useWidth()
  const { task, column, count } = columnLayout(width, longestCell(rows))
  const paged = useConfigPage(configs.length, count)
  const shown = configs.slice(paged.start, paged.end)
  const cellsOf = (cells: GridCell[], of: Config[]) =>
    of.map((config) => cells.find((cell) => cell.config === config.slug)!)

  const heads = useMarkNavigation(
    shown.map(({ slug }) => headId(slug)),
    nextMarkByPosition
  )
  const cells = useMarkNavigation(
    rows.flatMap((row) =>
      cellsOf(row.cells, shown)
        .filter((cell) => cell.trials.length > 0)
        .map(cellId)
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
        cell.trials.length > 0 ? [{ id: cellId(cell), column: at }] : []
      )
    )

  return (
    <section
      aria-label="By task"
      className="min-w-0 rounded-sm border border-line bg-surface px-6 py-4 text-sm"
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
                      countPick("config", config.slug, config.failed)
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
                    const hasTrials = cell.trials.length > 0
                    return (
                      <TableCell
                        key={cell.config}
                        data-mark-id={hasTrials ? cellId(cell) : undefined}
                        {...(hasTrials &&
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
                          tabIndex={
                            hasTrials ? cells.tabIndexOf(cellId(cell)) : -1
                          }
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
      <Pager paged={paged} unit="configs" className="pt-3" />
    </section>
  )
}

/** Each config of the trials in column order, with the agent of its newest trial. */
function useConfigs(trials: TrialListItem[]): Config[] {
  const summary = useEvalData().summary.data
  return useMemo(() => {
    const slugs = configOrder(trials)
    const labels = headNames(slugs)
    return slugs.map((slug, at) => {
      const own = trials.filter((trial) => trial.config_slug === slug)
      const newest = own.reduce((a, b) => (runOrder(a) > runOrder(b) ? a : b))
      const agent = summary && distinctAgents([newest], summary)[0]
      return {
        slug,
        label: labels[at],
        program: agent?.program ?? null,
        model: agent?.model ?? null,
        failed: own.filter((trial) => trial.verdict === "fail").length,
      }
    })
  }, [trials, summary])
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

/** A cell with trials is named by its first: no two cells share a trial. */
const cellId = (cell: GridCell) => cell.trials[0].trial_id

function longestCell(rows: { cells: GridCell[] }[]): number {
  return Math.max(
    0,
    ...rows.flatMap(({ cells }) => cells.map((cell) => cellText(cell).length))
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
      </Tooltip.Trigger>
      <Tooltip.Portal>
        <Tooltip.Positioner side="top" sideOffset={4} className="z-50">
          <Tooltip.Popup className="max-w-xs rounded-sm border border-line bg-raised px-2 py-1 text-xs text-text">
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
  tabIndex,
}: {
  task: string
  cell: GridCell
  tabIndex: number
}) {
  const { config, trials, passed } = cell
  if (trials.length === 0) return null
  const graded = trials.filter(isGraded).length
  const toOpen = trials.find((trial) => trial.verdict !== "pass") ?? trials[0]
  const meaning =
    graded === 0
      ? `no verdict on ${trials.length}`
      : `${passed} of ${graded} passed`
  return (
    <button
      type="button"
      tabIndex={tabIndex}
      title={meaning}
      aria-label={`${task}, ${config}: ${meaning}`}
      onClick={() => navigate(trialPath(task, config, toOpen.trial_id))}
      className={cn(
        "cursor-pointer rounded-sm px-0.5 py-0.5 outline-ring hover:bg-raised focus-visible:outline-2",
        graded === 0 && "text-muted"
      )}
    >
      {cellText(cell)}
    </button>
  )
}
