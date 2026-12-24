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
import {
  formatPercent,
  gradingErrors,
  withoutGrade,
} from "@/components/sift/format"
import { ProgramName } from "@/components/sift/ModelName"
import { modelParts, programMark } from "@/components/sift/modelProvider"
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
import type { Summary, TrialListItem } from "@/lib/api"
import { type Agent, distinctAgents } from "@/lib/data/agents"
import { type Consistency, consistencyByConfig } from "@/lib/data/consistency"
import { type Currency, formatCost } from "@/lib/data/cost"
import { groupBy } from "@/lib/data/groupBy"
import { cn } from "@/lib/utils"

import { ConfigDialog } from "./ConfigDialog"
import {
  type ConfigRow,
  FIRST_DIRECTION,
  rankConfigRows,
  type Sort,
  type SortKey,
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
}: {
  figures: ConfigFigures[]
  /** The trials the filters select, of any config. */
  trials: TrialListItem[]
  summary: Summary
  series: ChartSeries[]
  currency: Currency
}) {
  const [sort, setSort] = useState<Sort>({
    key: "passRate",
    direction: FIRST_DIRECTION.passRate,
  })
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
  const { rated, unrated } = rankConfigRows(rows, sort)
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
    currency,
  })
  const sortProps = { sort, onSort: setSort }

  return (
    <section
      aria-label="Configs"
      className="@container min-w-0 rounded-sm border border-line bg-surface text-sm"
    >
      <Table className="[&_th]:px-1[&_th:first-child]:pl-4 font-mono text-xs [&_td]:px-1 [&_td:first-child]:pl-4 [&_td:last-child]:pr-4 [&_th:last-child]:pr-4">
        <TableHeader>
          <TableRow className="hover:bg-transparent">
            <TableHead scope="col" className={cn(HEAD, STICKY)}>
              config
            </TableHead>
            <TableHead scope="col" className={HEAD}>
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
            <SortHead {...sortProps} sortKey="trials" isAtRight>
              trials
            </SortHead>
            <SortHead {...sortProps} sortKey="tasks">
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
      <p className="flex flex-wrap justify-between gap-x-6 gap-y-1 border-t border-line px-4 py-2 text-xs text-muted">
        <span>
          A row opens the config. Amber range: where the rate could land if the
          shaky trials changed.
        </span>
        <span>
          Tasks: bright passes every repeat, grey sometimes, dark never
        </span>
      </p>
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
  children,
}: {
  sortKey: SortKey
  sort: Sort
  onSort: (sort: Sort) => void
  isAtRight?: boolean
  children: ReactNode
}) {
  const direction = sort.key === sortKey ? sort.direction : undefined
  const reversed = direction === "ascending" ? "descending" : "ascending"
  return (
    <TableHead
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
      <TableCell className={cn(STICKY, "group-hover:bg-raised")}>
        <span className="flex items-center gap-2">
          <AgentMark program={first?.program ?? null} />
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
      </TableCell>
      <TableCell className="text-muted">
        <AgentText agent={first} />
      </TableCell>
    </>
  )
}

function AgentMark({ program }: { program: string | null }) {
  return (
    <span className="flex size-5 shrink-0 items-center justify-center text-muted">
      {program && programMark(program) ? (
        <ProgramName program={program} />
      ) : (
        <SquareTerminal className="size-4" aria-hidden />
      )}
    </span>
  )
}

/** Program and model, on two lines where the table is too narrow for one. */
function AgentText({ agent }: { agent: Agent | undefined }) {
  const program = agent?.program ?? "no program"
  const model = agent?.model ? modelParts(agent.model).name : "no model"
  return (
    <span
      title={`${program}, ${agent?.model ?? "no model"}`}
      className={cn(
        "flex max-w-30 flex-col",
        "@min-[1160px]:max-w-64 @min-[1160px]:flex-row @min-[1160px]:gap-1.5"
      )}
    >
      <span className="shrink-0">{program}</span>
      <span className="truncate">{model}</span>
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
          <TableCell className="text-undecided">
            {warning && (
              <span className="-ml-1 flex items-center">
                <TrustMark {...warning} label="pass rate" />
                {tooFew ? (
                  <span className="max-w-24 whitespace-normal">
                    {tooFew.count} {tooFew.count === 1 ? "trial" : "trials"}:
                    too few to rely on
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
          <span className="flex items-center gap-1 [&_button]:-mx-1">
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
        ) : (
          "new"
        )}
      </TableCell>
      <TableCell>
        <Outcomes figures={figures} trials={trials} />
      </TableCell>
      <CostAndTrialCells {...props} />
      <TableCell>
        {consistency && <TaskStrip consistency={consistency} />}
      </TableCell>
    </OpeningRow>
  )
}

function UnratedRow(props: RowProps) {
  const { figures, trials } = props.row
  return (
    <OpeningRow config={figures.config} onOpen={props.onOpen}>
      <NameCells {...props} isFaint />
      <TableCell colSpan={4} className="text-muted">
        <span className="flex gap-2">
          <span className="w-10 text-right">none</span>
          <span className="whitespace-normal">
            {whyUnrated(figures, trials)}
          </span>
        </span>
      </TableCell>
      <CostAndTrialCells {...props} />
      <TableCell />
    </OpeningRow>
  )
}

function CostAndTrialCells({ row: { figures, trials }, currency }: RowProps) {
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
          formatCost(averageCostUsd, currency)
        )}
      </TableCell>
      <TableCell className="text-right">{trials.length}</TableCell>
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
  const label =
    low === high
      ? `pass rate ${formatPercent(rate)}`
      : `pass rate ${formatPercent(rate)}, could be ${formatPercent(low)} to ${formatPercent(high)}`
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

/** How a config's trials ended where that was neither a pass nor a fail, or not the agent's answer. */
function troubles(figures: ConfigFigures, trials: TrialListItem[]) {
  const agentErrors = trials.filter(({ status }) => status === "agent_error")
  const timeouts = agentErrors.filter(({ record_gaps }) =>
    record_gaps.includes("run stopped at its timeout")
  ).length
  const infraErrors = trials.filter(
    ({ status, verdict }) => status === "infra_error" && verdict === "ungraded"
  ).length
  const counted = (count: number, one: string) =>
    count > 0 && `${count} ${one}${count === 1 ? "" : "s"}`
  return [
    counted(timeouts, "timeout"),
    counted(agentErrors.length - timeouts, "agent error"),
    counted(infraErrors, "infra error"),
    figures.errored > 0 && gradingErrors(figures.errored),
    figures.ungraded > infraErrors &&
      withoutGrade(figures.ungraded - infraErrors),
  ].filter((text) => typeof text === "string")
}

function whyUnrated(figures: ConfigFigures, trials: TrialListItem[]) {
  const hasNeverRun = trials.every(({ status }) => status === "infra_error")
  const reasons = troubles(figures, trials).join(", ")
  return `${hasNeverRun ? "never ran" : "ran, not graded"}: ${reasons}`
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
  { list: "passSometimes", state: "passes only sometimes", color: "bg-muted" },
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
