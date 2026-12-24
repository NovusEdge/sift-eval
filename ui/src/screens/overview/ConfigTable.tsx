import { ChevronDown, ChevronRight, SquareTerminal } from "lucide-react"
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
import { ShareBar } from "@/components/sift/ShareBar"
import { TrustMark } from "@/components/sift/TrustMark"
import { Button } from "@/components/ui/button"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import type { Summary, TrialListItem } from "@/lib/api"
import { type Agent, distinctAgents } from "@/lib/data/agents"
import { type Consistency, consistencyByConfig } from "@/lib/data/consistency"
import { type Currency, formatCost } from "@/lib/data/cost"
import { groupBy } from "@/lib/data/groupBy"
import { isGraded } from "@/lib/data/passRate"
import { useIsHidden } from "@/lib/prune"
import { cn } from "@/lib/utils"

import { PassRateExpand } from "./ChartTiles"
import { ConfigDialog } from "./ConfigDialog"
import {
  type ConfigRow,
  FIRST_DIRECTION,
  type OpenedRows,
  rankConfigRows,
  shownRows,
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

/** One row per config among the filtered trials. A row opens the config's dialog. */
export function ConfigTable({
  figures,
  trials,
  summary,
  series,
  currency,
  sort,
  onSort,
  openedRows,
  onOpenedRowsChange,
}: {
  figures: ConfigFigures[]
  /** The trials the filters select, of any config. */
  trials: TrialListItem[]
  summary: Summary
  series: ChartSeries[]
  currency: Currency
  /** Held by the screen: a filter change swaps the table for a skeleton. */
  sort: Sort
  onSort: (sort: Sort) => void
  /** Held by the screen for the same reason. */
  openedRows: OpenedRows
  onOpenedRowsChange: (opened: OpenedRows) => void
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
  const { rated, unrated, allLabel, unratedLabel } = shownRows(
    ranked,
    openedRows
  )
  const leadConfig = series.find(({ color }) => color === "accent")?.config
  const opened = figures.find(({ config }) => config === dialog.config)
  const isTrendHidden = useIsHidden("overview.trend")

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
    currency,
  })
  const sortProps = { sort, onSort }

  return (
    <section
      aria-label="Configs"
      className="@container min-w-0 rounded-sm border border-line bg-surface text-sm"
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
            <TableHead
              data-block="overview.table.agent-model"
              scope="col"
              className={HEAD}
            >
              agent, model
            </TableHead>
            <SortHead
              {...sortProps}
              sortKey="passRate"
              // The pass rate dialog opens from its tile, so the header stands in for it.
              help={
                isTrendHidden && (
                  <PassRateExpand
                    trials={trials}
                    series={series}
                    leadLastBatch={
                      figures.find(({ config }) => config === leadConfig)
                        ?.lastBatch ?? null
                    }
                  />
                )
              }
            >
              pass rate
            </SortHead>
            <TableHead
              data-block="overview.table.could-be"
              scope="col"
              className={HEAD}
            >
              could be
            </TableHead>
            <SortHead
              {...sortProps}
              data-block="overview.table.last-batch"
              sortKey="lastBatch"
            >
              last batch
            </SortHead>
            <SortHead
              {...sortProps}
              data-block="overview.table.passed-failed"
              sortKey="outcomes"
            >
              <span className="inline-block w-16 align-middle whitespace-normal @min-[1160px]:w-auto">
                passed · failed
              </span>
            </SortHead>
            <SortHead
              {...sortProps}
              data-block="overview.table.cost"
              sortKey="cost"
              isAtRight
            >
              cost
            </SortHead>
            <SortHead
              {...sortProps}
              data-block="overview.table.trials"
              sortKey="trials"
              isAtRight
            >
              trials
            </SortHead>
            <SortHead
              {...sortProps}
              data-block="overview.table.tasks"
              sortKey="tasks"
              help={
                <HelpTip label="What the tasks strip shows">
                  <p>
                    One cell for each task with a graded trial. Above{" "}
                    {MOST_TASK_CELLS} tasks, one segment for each state.
                  </p>
                  <ul className="flex flex-col gap-1">
                    {TASK_STATES.map(({ state, color }) => (
                      <li key={state} className="flex items-center gap-2">
                        <span aria-hidden className={cn("h-3 w-2.5", color)} />
                        {state}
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
      {(allLabel || unratedLabel) && (
        <div className="flex flex-wrap items-center gap-2 border-t border-line px-4 py-2">
          {allLabel && (
            <Button
              variant="secondary"
              size="xs"
              aria-expanded={openedRows.isAll}
              onClick={() =>
                onOpenedRowsChange({
                  isAll: !openedRows.isAll,
                  showsUnrated: !openedRows.isAll,
                })
              }
            >
              {allLabel}
            </Button>
          )}
          {unratedLabel && (
            <Button
              variant="ghost"
              size="xs"
              aria-expanded={openedRows.showsUnrated}
              onClick={() =>
                onOpenedRowsChange({
                  ...openedRows,
                  showsUnrated: !openedRows.showsUnrated,
                })
              }
            >
              {openedRows.showsUnrated ? (
                <ChevronDown aria-hidden className="size-3.5" />
              ) : (
                <ChevronRight aria-hidden className="size-3.5" />
              )}
              {unratedLabel}
            </Button>
          )}
        </div>
      )}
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
          currency={currency}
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
  help,
  children,
  "data-block": block,
}: {
  /** The name the prune panel hides the column by. */
  "data-block"?: string
  sortKey: SortKey
  sort: Sort
  onSort: (sort: Sort) => void
  isAtRight?: boolean
  /** A control after the sort button, outside it: a button cannot hold another. */
  help?: ReactNode
  children: ReactNode
}) {
  const direction = sort.key === sortKey ? sort.direction : undefined
  const reversed = direction === "ascending" ? "descending" : "ascending"
  return (
    <TableHead
      data-block={block}
      scope="col"
      aria-sort={direction}
      className={cn(HEAD, isAtRight && "text-right")}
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
  currency: Currency
}

/** A table row that opens its config when clicked anywhere but on a control of its own. */
function OpeningRow({
  config,
  onOpen,
  children,
}: {
  config: string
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
        className={cn(STICKY, "h-auto py-2 font-normal group-hover:bg-raised")}
      >
        <span className="flex items-center gap-2">
          <AgentMark agent={first} />
          <button
            type="button"
            data-opens-config
            aria-haspopup="dialog"
            title={figures.config}
            onClick={(event) => onOpen(event.currentTarget.closest("tr")!)}
            className={cn(
              "max-w-36 cursor-pointer truncate rounded-sm text-left text-xs outline-ring focus-visible:outline-2 focus-visible:outline-offset-2 @min-[1160px]:max-w-56 @min-[1160px]:text-sm",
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
      </TableHead>
      <TableCell data-block="overview.table.agent-model" className="text-muted">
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
function AgentText({ agent }: { agent: Agent | undefined }) {
  const program = agent?.program ?? "no program"
  return (
    <span
      title={`${program}, ${agent?.model ?? "no model"}`}
      className={cn(
        "flex max-w-30 flex-col",
        "@min-[1160px]:max-w-64 @min-[1160px]:flex-row @min-[1160px]:gap-1.5"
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
  const { config, passRate, warning, lastBatch } = figures
  const tooFew = warning?.reasons.find(({ reason }) => reason === "few-trials")
  return (
    <OpeningRow config={config} onOpen={props.onOpen}>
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
          <TableCell
            data-block="overview.table.could-be"
            className="text-undecided"
          >
            {warning && (
              <span className="-ml-1 flex items-center">
                <TrustMark {...warning} label="pass rate" />
                {tooFew ? (
                  // The mark's popover gives the reason; the sentence wrapped to three lines.
                  <span className="whitespace-nowrap">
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
      <TableCell data-block="overview.table.last-batch" className="text-muted">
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
        ) : trials.some(
            (trial) => isGraded(trial) && trial.batch_id !== null
          ) ? (
          "new"
        ) : (
          <span title="no graded trial has a batch">–</span>
        )}
      </TableCell>
      <TableCell data-block="overview.table.passed-failed">
        <Outcomes figures={figures} trials={trials} />
      </TableCell>
      <CostAndTrialCells {...props} />
      <TableCell data-block="overview.table.tasks">
        {consistency && <TaskStrip consistency={consistency} />}
      </TableCell>
    </OpeningRow>
  )
}

function UnratedRow(props: RowProps) {
  const { figures, trials } = props.row
  // The reason spans pass rate to passed · failed. A pruned column is no longer there to
  // span, and the span would push the cells after it out from under their headers.
  const prunedColumns = [
    useIsHidden("overview.table.could-be"),
    useIsHidden("overview.table.last-batch"),
    useIsHidden("overview.table.passed-failed"),
  ].filter(Boolean).length
  return (
    <OpeningRow config={figures.config} onOpen={props.onOpen}>
      <NameCells {...props} isFaint />
      <TableCell colSpan={4 - prunedColumns} className="text-muted">
        <span className="flex gap-2">
          <span className="w-10 text-right">none</span>
          <span className="whitespace-normal">
            {whyUnrated(figures, trials)}
          </span>
        </span>
      </TableCell>
      <CostAndTrialCells {...props} />
      <TableCell data-block="overview.table.tasks" />
    </OpeningRow>
  )
}

function CostAndTrialCells({ row: { figures, trials }, currency }: RowProps) {
  const { averageCostUsd } = figures
  return (
    <>
      <TableCell
        data-block="overview.table.cost"
        title="average cost of one trial"
        className={cn("text-right", averageCostUsd === null && "text-muted")}
      >
        {averageCostUsd === null ? (
          <span className="inline-block w-14 leading-3.5 whitespace-normal">
            not recorded
          </span>
        ) : (
          formatCost(averageCostUsd, currency)
        )}
      </TableCell>
      <TableCell data-block="overview.table.trials" className="text-right">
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
        "relative block w-14",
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
          className="flex h-1.5 w-10 shrink-0 gap-px @min-[1160px]:w-20"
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

const TASK_STATES = [
  { list: "passEvery", state: "passes every repeat", color: "bg-text" },
  {
    list: "passSometimes",
    state: "passes only sometimes",
    color: "bg-muted-foreground",
  },
  { list: "neverPassed", state: "never passes", color: "bg-line" },
] as const

/** A cell for each task, or with many tasks a segment for each state, as long as its share. */
function TaskStrip({ consistency }: { consistency: Consistency }) {
  const groups = TASK_STATES.map((group) => ({
    ...group,
    tasks: consistency[group.list],
  })).filter(({ tasks }) => tasks.length > 0)
  const isProportional = consistency.tasks > MOST_TASK_CELLS
  const cells = isProportional
    ? groups.map(({ state, color, tasks }) => ({
        key: state,
        title: `${tasks.length} of ${consistency.tasks} tasks: ${state}\n${tasks.join("\n")}`,
        color,
        size: tasks.length,
      }))
    : groups.flatMap(({ state, color, tasks }) =>
        tasks.map((task) => ({
          key: task,
          title: `${task}: ${state}`,
          color,
          size: 1,
        }))
      )
  return (
    <span
      role="img"
      aria-label={`${consistency.tasks} tasks: ${groups.map(({ state, tasks }) => `${tasks.length} ${state}`).join(", ")}`}
      className={cn("flex h-3 w-14 gap-px", "@min-[1160px]:w-28")}
    >
      {cells.map(({ key, title, color, size }) => (
        <span
          key={key}
          title={title}
          // The cap keeps the cells of a config with few tasks the size of the others'.
          className={cn("max-w-2.5", isProportional && "max-w-none", color)}
          style={{ flex: `${size} 1 0` }}
        />
      ))}
    </span>
  )
}
