import { SquareTerminal } from "lucide-react"
import {
  type MouseEvent,
  type ReactNode,
  useMemo,
  useRef,
  useState,
} from "react"

import { ChangeArrow } from "@/components/sift/ChangeArrow"
import type { ChartSeries } from "@/components/sift/charts/PassRateLine"
import { formatPercent } from "@/components/sift/format"
import { HelpTip } from "@/components/sift/HelpTip"
import { AgentLogo, ModelText } from "@/components/sift/ModelName"
import { Pager } from "@/components/sift/Pager"
import { usePaged } from "@/components/sift/paging"
import { RepeatFill } from "@/components/sift/charts/RepeatFill"
import { REPEAT_NAMES } from "@/components/sift/charts/repeatStates"
import { ShareBar } from "@/components/sift/ShareBar"
import { TrustMark } from "@/components/sift/TrustMark"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { pickable } from "@/composer/pickable"
import { countPick } from "@/composer/picks"
import type { Summary, TrialListItem } from "@/lib/api"
import { type Agent, distinctAgents } from "@/lib/data/agents"
import {
  type Consistency,
  consistencyByConfig,
  outcomesByState,
  REPEAT_STATES,
} from "@/lib/data/consistency"
import { formatCost } from "@/lib/data/cost"
import { groupBy } from "@/lib/data/groupBy"
import { isGraded } from "@/lib/data/passRate"
import { useSearch } from "@/lib/route"
import { cn } from "@/lib/utils"

import { ConfigDialog } from "./ConfigDialog"
import {
  type ConfigRow,
  FIRST_DIRECTION,
  rankConfigRows,
  type Sort,
  type SortKey,
  troubles,
  whyUnrated,
} from "./configRows"
import type { ConfigFigures } from "./figures"

const COLUMN_COUNT = 9
/** Above this many tasks, one cell each would be too thin to tell apart. */
const MOST_TASK_CELLS = 24

const HEAD = "h-10 text-xs font-normal text-muted"
/** Stays in view while the table scrolls sideways, so a row keeps its name. */
const STICKY = "sticky left-0 z-10 bg-surface"
/**
 * All nine columns need 880px. A narrower table leaves these out: the agent goes under the
 * config's name, and the config's dialog has its trials and tasks.
 */
const WIDE_ONLY = "hidden @min-[880px]:table-cell"

/** One row per config among the filtered trials. A row opens the config's dialog. */
export function ConfigTable({
  figures,
  trials,
  summary,
  series,
  sort,
  onSort,
}: {
  figures: ConfigFigures[]
  /** The trials the filters select, of any config. */
  trials: TrialListItem[]
  summary: Summary
  series: ChartSeries[]
  /** Held by the screen: a filter change swaps the table for a skeleton. */
  sort: Sort
  onSort: (sort: Sort) => void
}) {
  // The config stays while its dialog is closed, for the closing animation.
  const [dialog, setDialog] = useState({ config: "", isOpen: false })
  const openedRowRef = useRef<HTMLTableRowElement>(null)

  const rows = useMemo(() => {
    const own = groupBy(trials, (trial) => trial.config_slug)
    const consistency = new Map(
      consistencyByConfig(trials).map((entry) => [entry.config, entry])
    )
    return figures.map((entry) => ({
      figures: entry,
      trials: own.get(entry.config) ?? [],
      consistency: consistency.get(entry.config),
    }))
  }, [figures, trials])
  const ranked = rankConfigRows(rows, sort)
  // Overview applies the batch itself, so a change of batch does not remount the table.
  const search = useSearch()
  const paged = usePaged(
    [...ranked.rated, ...ranked.unrated],
    "configs",
    JSON.stringify([sort, search])
  )
  const rated = paged.rows.filter(({ figures }) => figures.passRate !== null)
  const unrated = paged.rows.filter(({ figures }) => figures.passRate === null)
  const leadConfig = series.find(({ color }) => color === "accent")?.config
  const opened = figures.find(({ config }) => config === dialog.config)

  function open(row: HTMLTableRowElement) {
    openedRowRef.current = row
    // The dialog returns focus to where it was when it opened.
    row.querySelector<HTMLButtonElement>("[data-opens-config]")?.focus({
      preventScroll: true,
    })
    setDialog({ config: row.dataset.config!, isOpen: true })
  }

  const rowProps = (row: ConfigRow) => ({
    row,
    onOpen: open,
    summary,
  })
  const sortProps = { sort, onSort }

  return (
    <section
      aria-label="Configs"
      className="@container min-w-0 overflow-clip rounded-xl border border-line bg-surface text-sm"
    >
      {/* One string per group: prettier's class sorting joins some of these without a space. */}
      <Table
        className={cn(
          "font-mono text-xs",
          "[&_td]:px-1 [&_td:first-child]:pl-4 [&_td:last-child]:pr-4",
          "[&_th]:px-1",
          "[&_th:first-child]:pl-4",
          "[&_th:last-child]:pr-4"
        )}
      >
        <TableHeader>
          <TableRow className="hover:bg-transparent">
            <TableHead scope="col" className={cn(HEAD, STICKY)}>
              config
            </TableHead>
            <TableHead scope="col" className={cn(HEAD, WIDE_ONLY)}>
              agent, model
            </TableHead>
            <SortHead {...sortProps} sortKey="passRate">
              pass rate
            </SortHead>
            <TableHead scope="col" className={HEAD}>
              could be
            </TableHead>
            <SortHead {...sortProps} sortKey="lastBatch">
              last batch
            </SortHead>
            <SortHead {...sortProps} sortKey="outcomes">
              <span className="inline-block w-16 align-middle whitespace-normal @min-[1160px]:w-auto">
                passed · failed
              </span>
            </SortHead>
            <SortHead {...sortProps} sortKey="cost" isAtRight>
              cost
            </SortHead>
            <SortHead
              {...sortProps}
              sortKey="trials"
              isAtRight
              className={WIDE_ONLY}
            >
              trials
            </SortHead>
            <SortHead
              {...sortProps}
              sortKey="tasks"
              className={WIDE_ONLY}
              help={
                <HelpTip label="What the tasks strip shows">
                  <p>
                    One cell for each task with a graded run. Above{" "}
                    {MOST_TASK_CELLS} tasks, one segment for each state.
                  </p>
                  <ul className="flex flex-col gap-1">
                    {REPEAT_STATES.map((state) => (
                      <li key={state} className="flex items-center gap-2">
                        <RepeatFill state={state} className="h-3 w-2.5" />
                        {REPEAT_NAMES[state]}
                      </li>
                    ))}
                  </ul>
                </HelpTip>
              }
            >
              tasks
            </SortHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {rated.map((row) => (
            <RatedRow
              key={row.figures.config}
              {...rowProps(row)}
              isLead={row.figures.config === leadConfig}
            />
          ))}
          {unrated.length > 0 && (
            <TableRow className="hover:bg-transparent">
              <TableHead
                scope="rowgroup"
                colSpan={COLUMN_COUNT}
                className={cn(HEAD, "h-11 align-bottom")}
              >
                <span className="sticky left-4 inline-block pb-2 font-sans">
                  No pass rate: nothing from these was graded
                </span>
              </TableHead>
            </TableRow>
          )}
          {unrated.map((row) => (
            <UnratedRow key={row.figures.config} {...rowProps(row)} />
          ))}
        </TableBody>
      </Table>
      <Pager
        paged={paged}
        unit="configs"
        className="border-t border-line px-4 py-2"
      />
      {opened && (
        <ConfigDialog
          key={opened.config}
          open={dialog.isOpen}
          onOpenChange={(isOpen) =>
            setDialog({ config: opened.config, isOpen })
          }
          originRef={openedRowRef}
          figures={opened}
          trials={trials}
          summary={summary}
          series={series}
        />
      )}
    </section>
  )
}

function SortHead({
  sortKey,
  sort,
  onSort,
  isAtRight = false,
  className,
  help,
  children,
}: {
  sortKey: SortKey
  sort: Sort
  onSort: (sort: Sort) => void
  isAtRight?: boolean
  className?: string
  /** A control after the sort button, outside it: a button cannot hold another. */
  help?: ReactNode
  children: ReactNode
}) {
  const direction = sort.key === sortKey ? sort.direction : undefined
  const reversed = direction === "ascending" ? "descending" : "ascending"
  return (
    <TableHead
      scope="col"
      aria-sort={direction}
      className={cn(HEAD, isAtRight && "text-right", className)}
    >
      <button
        type="button"
        onClick={() =>
          onSort({
            key: sortKey,
            direction: direction ? reversed : FIRST_DIRECTION[sortKey],
          })
        }
        className={cn(
          "cursor-pointer rounded-sm outline-ring hover:text-text focus-visible:outline-2",
          direction && "text-text"
        )}
      >
        {children}
        <span aria-hidden className="ml-1">
          {direction ? (direction === "ascending" ? "▲" : "▼") : "↕"}
        </span>
      </button>
      {help}
    </TableHead>
  )
}

type RowProps = {
  row: ConfigRow
  onOpen: (row: HTMLTableRowElement) => void
  summary: Summary
}

/** A table row that opens its config when clicked anywhere but on a control of its own. */
function OpeningRow({
  figures: { config, warning },
  onOpen,
  children,
}: {
  figures: ConfigFigures
  onOpen: RowProps["onOpen"]
  children: ReactNode
}) {
  function openFromRow(event: MouseEvent<HTMLTableRowElement>) {
    const target = event.target as Element
    // React also reports clicks in a trust mark's popover here, though it is drawn elsewhere.
    const isInRow = event.currentTarget.contains(target)
    if (!isInRow || target.closest("a, button")) return
    // A drag that selects text in the row ends in a click too.
    if (window.getSelection()?.toString()) return
    onOpen(event.currentTarget)
  }
  return (
    <TableRow
      data-config={config}
      {...pickable(`config:${config}`, () =>
        countPick("config", config, { warning })
      )}
      onClick={openFromRow}
      className="group h-11 cursor-pointer border-line hover:bg-raised"
    >
      {children}
    </TableRow>
  )
}

/** The cells every row starts with: the config's name, then its agent. */
function NameCells({
  row: { figures, trials },
  onOpen,
  summary,
  isFaint,
}: RowProps & { isFaint: boolean }) {
  const agents = useMemo(
    () => distinctAgents(trials, summary),
    [trials, summary]
  )
  const [first] = agents
  const others = agents.length - 1
  return (
    <>
      <TableHead
        scope="row"
        className={cn(
          STICKY,
          // Two lines of text in a narrow table, in the height of a row with one.
          "h-auto py-1.5 font-normal group-hover:bg-raised @min-[880px]:py-2"
        )}
      >
        <span className="flex items-center gap-2">
          <AgentMark agent={first} />
          <span className="flex min-w-0 flex-col">
            <span className="flex items-center gap-2">
              <button
                type="button"
                data-opens-config
                aria-haspopup="dialog"
                title={figures.config}
                onClick={(event) => onOpen(event.currentTarget.closest("tr")!)}
                className={cn(
                  "max-w-28 cursor-pointer truncate rounded-sm text-left text-xs outline-ring focus-visible:outline-2 focus-visible:outline-offset-2 @min-[660px]:max-w-36 @min-[1160px]:max-w-56 @min-[1160px]:text-sm",
                  isFaint && "text-muted"
                )}
              >
                {figures.config}
              </button>
              {others > 0 && (
                <span
                  title={`${agents.length} agents ran this config`}
                  className="text-muted"
                >
                  +{others}
                </span>
              )}
            </span>
            <AgentText
              agent={first}
              className="max-w-28 flex-row gap-1.5 text-muted @min-[660px]:max-w-36 @min-[880px]:hidden"
            />
          </span>
        </span>
      </TableHead>
      <TableCell className={cn("text-muted", WIDE_ONLY)}>
        <AgentText agent={first} />
      </TableCell>
    </>
  )
}

function AgentMark({ agent }: { agent: Agent | undefined }) {
  return (
    <span className="flex size-5 shrink-0 items-center justify-center text-muted">
      <AgentLogo
        program={agent?.program ?? null}
        model={agent?.model}
        fallback={<SquareTerminal className="size-4" aria-hidden />}
      />
    </span>
  )
}

/** Program and model, on two lines where the table is too narrow for one. */
function AgentText({
  agent,
  className,
}: {
  agent: Agent | undefined
  className?: string
}) {
  const program = agent?.program ?? "no program"
  return (
    <span
      title={`${program}, ${agent?.model ?? "no model"}`}
      className={cn(
        "flex max-w-30 flex-col",
        "@min-[1160px]:max-w-64 @min-[1160px]:flex-row @min-[1160px]:gap-1.5",
        className
      )}
    >
      <span className="shrink-0">{program}</span>
      {agent?.model ? (
        <ModelText model={agent.model} nameClassName="truncate" />
      ) : (
        <span className="truncate">no model</span>
      )}
    </span>
  )
}

function RatedRow({ isLead, ...props }: RowProps & { isLead: boolean }) {
  const { figures, trials, consistency } = props.row
  const { passRate, warning, lastBatch } = figures
  const tooFew = warning?.reasons.find(({ reason }) => reason === "few-trials")
  return (
    <OpeningRow figures={figures} onOpen={props.onOpen}>
      <NameCells {...props} isFaint={!!tooFew} />
      {passRate && (
        <>
          <TableCell>
            <span className="flex items-center gap-2">
              <span
                className={cn(
                  "w-10 text-right text-base",
                  tooFew && "text-muted"
                )}
              >
                {formatPercent(passRate.rate)}
              </span>
              {!tooFew && (
                <RateBar
                  range={passRate}
                  isLead={isLead}
                  isShaky={warning !== null}
                />
              )}
            </span>
          </TableCell>
          <TableCell className="text-undecided">
            {warning && (
              <span className="-ml-1 flex items-center">
                <TrustMark {...warning} label="pass rate" />
                {tooFew ? (
                  // The mark's popover gives the reason; the sentence wrapped to three lines.
                  <span className="inline-block w-14 leading-3.5 @min-[660px]:w-auto @min-[660px]:whitespace-nowrap">
                    only {tooFew.count}{" "}
                    {tooFew.count === 1 ? "trial" : "trials"}
                  </span>
                ) : (
                  `${Math.round(passRate.low * 100)} to ${Math.round(passRate.high * 100)}`
                )}
              </span>
            )}
          </TableCell>
        </>
      )}
      <TableCell className="text-muted">
        {lastBatch ? (
          // A mark's button is wider than its symbol, so it may overlap the gaps.
          <span className="flex items-center gap-0.5 [&_button]:-mx-1">
            {formatPercent(lastBatch.rate)}
            {lastBatch.rateWarning && (
              <TrustMark {...lastBatch.rateWarning} label="last batch" />
            )}
            <span className="[&>span]:text-xs">
              <ChangeArrow
                rate={lastBatch.rate}
                previousRate={lastBatch.previousRate}
              />
            </span>
            {lastBatch.changeWarning && (
              <TrustMark {...lastBatch.changeWarning} label="change" />
            )}
          </span>
        ) : figures.isOnlyRunning ? (
          <span title="its batch is still running">
            –<span className="sr-only">its batch is still running</span>
          </span>
        ) : trials.some(
            (trial) => isGraded(trial) && trial.batch_id !== null
          ) ? (
          "new"
        ) : (
          <span title="no graded trial has a batch">?</span>
        )}
      </TableCell>
      <TableCell>
        <Outcomes figures={figures} trials={trials} />
      </TableCell>
      <CostAndTrialCells {...props} />
      <TableCell className={WIDE_ONLY}>
        {consistency && <TaskStrip consistency={consistency} />}
      </TableCell>
    </OpeningRow>
  )
}

function UnratedRow(props: RowProps) {
  const { figures, trials } = props.row
  return (
    <OpeningRow figures={figures} onOpen={props.onOpen}>
      <NameCells {...props} isFaint />
      {/* Spans pass rate to passed · failed. */}
      <TableCell colSpan={4} className="text-muted">
        <span className="flex gap-2">
          <span className="w-10 text-right">none</span>
          <span className="whitespace-normal">
            {whyUnrated(figures, trials)}
          </span>
        </span>
      </TableCell>
      <CostAndTrialCells {...props} />
      <TableCell className={WIDE_ONLY} />
    </OpeningRow>
  )
}

function CostAndTrialCells({ row: { figures, trials } }: RowProps) {
  const { averageCostUsd } = figures
  return (
    <>
      <TableCell
        title="average cost of one trial"
        className={cn("text-right", averageCostUsd === null && "text-muted")}
      >
        {averageCostUsd === null ? (
          <span className="inline-block w-14 leading-3.5 whitespace-normal">
            not recorded
          </span>
        ) : (
          formatCost(averageCostUsd)
        )}
      </TableCell>
      <TableCell className={cn("text-right", WIDE_ONLY)}>
        {trials.length}
      </TableCell>
    </>
  )
}

/** The pass rate as a bar, with the range it could take over it. */
function RateBar({
  range: { rate, low, high },
  isLead,
  isShaky,
}: {
  range: { rate: number; low: number; high: number }
  isLead: boolean
  /** The range is wide enough to warn about, so it is in amber and not faint. */
  isShaky: boolean
}) {
  const whose = isLead ? "lead config, " : ""
  const couldBe =
    low === high
      ? ""
      : `, could be ${formatPercent(low)} to ${formatPercent(high)}`
  const label = `${whose}pass rate ${formatPercent(rate)}${couldBe}`
  return (
    <span
      role="img"
      title={label}
      aria-label={label}
      className={cn(
        // Gives way first: the figure and its range are in text in the cells beside it.
        "relative hidden w-14 @min-[660px]:block",
        "@min-[1040px]:w-24",
        "@min-[1160px]:w-32"
      )}
    >
      <ShareBar
        share={rate}
        color={isLead ? "var(--color-accent)" : "var(--color-text)"}
        size="md"
      />
      {/* After the bar, whose track is opaque and would hide it. */}
      {low !== high && (
        <span
          className={cn(
            "absolute -inset-y-0.5",
            isShaky ? "border-x border-undecided bg-undecided/25" : "bg-text/15"
          )}
          style={{ left: `${low * 100}%`, right: `${(1 - high) * 100}%` }}
        />
      )}
    </span>
  )
}

function Outcomes({
  figures,
  trials,
}: {
  figures: ConfigFigures
  trials: TrialListItem[]
}) {
  const { passed, undecided, failed } = figures
  const decided = passed + failed
  return (
    <span className="flex flex-col">
      <span className="flex items-center gap-2">
        <span
          aria-hidden
          className="flex h-1.5 w-10 shrink-0 gap-px overflow-hidden rounded-[2.4px] @min-[1160px]:w-20"
        >
          {passed > 0 && (
            <span className="bg-pass" style={{ flexGrow: passed / decided }} />
          )}
          {failed > 0 && (
            <span className="bg-fail" style={{ flexGrow: failed / decided }} />
          )}
        </span>
        <span title={`${passed} passed, ${failed} failed`}>
          {passed} · {failed}
        </span>
      </span>
      {/* Under the bar: beside the counts, a note would widen the column past the screen. */}
      {undecided > 0 && (
        <span className="text-undecided">{undecided} undecided</span>
      )}
      {troubles(figures, trials).map((text) => (
        <span key={text} className="text-muted">
          {text}
        </span>
      ))}
    </span>
  )
}

/** A cell for each task, or with many tasks a segment for each state, as long as its share. */
function TaskStrip({ consistency }: { consistency: Consistency }) {
  const outcomes = outcomesByState(consistency)
  const drawn = REPEAT_STATES.reduce(
    (total, state) => total + outcomes[state].length,
    0
  )
  if (drawn === 0) {
    return <span title="no task has a verdict">?</span>
  }
  const isProportional = drawn > MOST_TASK_CELLS
  const cells = REPEAT_STATES.flatMap((state) => {
    const tasks = outcomes[state]
    if (!isProportional) {
      return tasks.map(({ task, graded }) => ({
        key: task,
        state,
        title:
          graded === 1
            ? `${task}: ${state === "pass" ? "passed" : "failed"} its one run`
            : `${task}: ${REPEAT_NAMES[state]}`,
        size: 1,
      }))
    }
    if (tasks.length === 0) return []
    const names = tasks.map(({ task }) => task).join("\n")
    return [
      {
        key: state,
        state,
        title: `${tasks.length} of ${drawn} tasks: ${REPEAT_NAMES[state]}\n${names}`,
        size: tasks.length,
      },
    ]
  })
  const counts = REPEAT_STATES.map(
    (state) => `${REPEAT_NAMES[state]} ${outcomes[state].length}`
  ).join(", ")
  return (
    <span
      role="img"
      aria-label={`${drawn} tasks: ${counts}`}
      className={cn("flex h-3 w-14 gap-px", "@min-[1160px]:w-28")}
    >
      {cells.map(({ key, state, title, size }) => (
        <span
          key={key}
          title={title}
          // The cap keeps the cells of a config with few tasks the size of the others'.
          className={cn("flex max-w-2.5", isProportional && "max-w-none")}
          style={{ flex: `${size} 1 0` }}
        >
          <RepeatFill state={state} className="size-full" />
        </span>
      ))}
    </span>
  )
}
