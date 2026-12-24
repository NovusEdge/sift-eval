import { Check, CircleQuestionMark, File, Wrench, X } from "lucide-react"
import {
  Fragment,
  type ReactElement,
  type ReactNode,
  useEffect,
  useEffectEvent,
  useRef,
  useState,
} from "react"

import { gradingErrors, withoutGrade } from "@/components/sift/format"
import { SplitBar } from "@/components/sift/SplitBar"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import type { ListedDecision, VerdictCounts } from "@/lib/api"
import {
  printable,
  rangeBetween,
  type UndecidedLine,
} from "@/lib/data/undecided"
import { cn } from "@/lib/utils"

import type { FocusRequest } from "./focusRequest"

const HEAD = "h-10 text-xs font-normal text-muted"
const COUNT = "w-14 text-right"
const DIMMED = "opacity-45"
const SHOWN_AT_FIRST = 200
const COLUMNS = 8
const CHECKBOX = "size-4 cursor-pointer align-middle accent-accent"
const COUNTED_APART = new Set([
  "pass",
  "uncertain",
  "fail",
  "error",
  "ungraded",
])

export function BlindSpotTable({
  lines,
  trialCount,
  onLine,
  openBehaviour,
  onToggle,
  renderRow,
  renderControls,
  renderEvidence,
  failures,
  ticked,
  onTick,
  isTickingOff,
  marked,
  markNote,
  selectAllFocus,
  onNothingToTick,
}: {
  lines: UndecidedLine[]
  /** Every trial the filters select, which a bar's length is a share of. */
  trialCount: number
  /** The decision on each line, or null on an open one. */
  onLine: ReadonlyMap<string, ListedDecision | null>
  openBehaviour: string | null
  onToggle: (behaviour: string) => void
  /** Draws the line's row around `cells`. */
  renderRow: (line: UndecidedLine, cells: ReactNode) => ReactElement
  renderControls: (line: UndecidedLine) => ReactNode
  /** What shows in a full-width row under the open line. */
  renderEvidence: (line: UndecidedLine) => ReactNode
  /** Why the last save or undo of a line failed, by behaviour. */
  failures: ReadonlyMap<string, string>
  ticked: ReadonlySet<string>
  onTick: (behaviours: string[], isTicked: boolean) => void
  isTickingOff: (behaviour: string) => boolean
  /** The lines a choice would act on, which stand out. */
  marked: ReadonlySet<string>
  /** Says why a line is marked, where no control in it does. */
  markNote: string | null
  /** Each new object moves the focus to the header's checkbox. */
  selectAllFocus: FocusRequest | null
  /** Called in place of that move when the checkbox is off. */
  onNothingToTick: () => void
}) {
  const [isShowingAll, setIsShowingAll] = useState(false)
  const shown = isShowingAll ? lines : lines.slice(0, SHOWN_AT_FIRST)
  /** The shown lines still to decide, which are those with a checkbox. */
  const tickable = shown
    .filter((line) => !onLine.get(line.behaviour))
    .map((line) => line.behaviour)
  const tickedCount = tickable.filter((each) => ticked.has(each)).length
  const isAllTicked = tickable.length > 0 && tickedCount === tickable.length
  /** Where a shift-click's range starts. */
  const lastTicked = useRef<string | null>(null)
  const selectAll = useRef<HTMLInputElement>(null)
  useEffect(() => {
    if (selectAll.current) {
      selectAll.current.indeterminate = tickedCount > 0 && !isAllTicked
    }
  })
  const moveToSelectAll = useEffectEvent(() => {
    if (selectAll.current?.disabled) onNothingToTick()
    else selectAll.current?.focus({ preventScroll: true })
  })
  useEffect(() => {
    if (selectAllFocus?.isWanted()) moveToSelectAll()
  }, [selectAllFocus])

  function tick(behaviour: string, isTicked: boolean, isRange: boolean) {
    if (isRange && lastTicked.current !== null) {
      onTick(rangeBetween(tickable, lastTicked.current, behaviour), isTicked)
    } else {
      onTick([behaviour], isTicked)
    }
    if (isTicked || isRange) lastTicked.current = behaviour
  }

  return (
    <div className="rounded-sm border border-line bg-surface">
      <Table className="font-mono [&_td:first-child]:pl-6 [&_td:last-child]:pr-6 [&_th:first-child]:pl-6 [&_th:last-child]:pr-6">
        <TableHeader>
          <TableRow className="hover:bg-transparent">
            <TableHead className={cn(HEAD, "w-px")}>
              <input
                ref={selectAll}
                type="checkbox"
                aria-label="Select all lines shown that are still to decide"
                checked={isAllTicked}
                disabled={tickable.every(isTickingOff)}
                onChange={() => onTick(tickable, !isAllTicked)}
                className={CHECKBOX}
              />
            </TableHead>
            <TableHead className={cn(HEAD, "w-2/5")}>behaviour</TableHead>
            <TableHead className={cn(HEAD, "text-right")}>trials</TableHead>
            <TableHead className={cn(HEAD, "w-2/5 pl-6")}>
              how they were graded
            </TableHead>
            <OutcomeHead label="passed">
              <Check aria-hidden className="size-3.5 text-pass" />
            </OutcomeHead>
            <OutcomeHead label="undecided">
              <CircleQuestionMark
                aria-hidden
                className="size-3.5 text-undecided"
              />
            </OutcomeHead>
            <OutcomeHead label="failed">
              <X aria-hidden className="size-3.5 text-fail" />
            </OutcomeHead>
            <TableHead className={HEAD}>
              <span className="sr-only">settle</span>
            </TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {shown.map((line) => {
            const isOpen = line.behaviour === openBehaviour
            const failure = failures.get(line.behaviour)
            const decision = onLine.get(line.behaviour) ?? null
            const cells = (
              <LineCells
                checkbox={
                  !decision && (
                    <input
                      type="checkbox"
                      aria-label={`Select ${line.name}`}
                      checked={ticked.has(line.behaviour)}
                      disabled={isTickingOff(line.behaviour)}
                      onChange={(event) =>
                        tick(
                          line.behaviour,
                          event.target.checked,
                          (event.nativeEvent as MouseEvent).shiftKey
                        )
                      }
                      className={CHECKBOX}
                    />
                  )
                }
                isMarked={marked.has(line.behaviour)}
                markNote={markNote}
                line={line}
                trialCount={trialCount}
                decision={decision}
                isOpen={isOpen}
                onToggle={onToggle}
                controls={renderControls(line)}
              />
            )
            return (
              <Fragment key={line.behaviour}>
                {renderRow(line, cells)}
                {failure && (
                  <FullWidthRow>
                    <p role="alert" className="break-words">
                      {printable(failure)}
                    </p>
                  </FullWidthRow>
                )}
                {isOpen && <FullWidthRow>{renderEvidence(line)}</FullWidthRow>}
              </Fragment>
            )
          })}
        </TableBody>
      </Table>
      {shown.length < lines.length && (
        <button
          type="button"
          onClick={() => setIsShowingAll(true)}
          className="w-full cursor-pointer rounded-sm border-t border-line py-3 text-sm outline-ring focus-visible:outline-2"
        >
          Show all {lines.length}
        </button>
      )}
    </div>
  )
}

function FullWidthRow({ children }: { children: ReactNode }) {
  return (
    <TableRow className="hover:bg-transparent">
      <TableCell colSpan={COLUMNS} className="font-sans whitespace-normal">
        {/* Takes the table's width and adds none, so that a long line of text cannot
            widen the columns. */}
        <div className="w-0 min-w-full">{children}</div>
      </TableCell>
    </TableRow>
  )
}

function OutcomeHead({
  label,
  children,
}: {
  label: string
  children: ReactNode
}) {
  return (
    <TableHead className={cn(HEAD, COUNT)}>
      <span
        role="img"
        title={label}
        aria-label={label}
        className="flex justify-end"
      >
        {children}
      </span>
    </TableHead>
  )
}

function LineCells({
  line,
  trialCount,
  decision,
  isOpen,
  onToggle,
  controls,
  checkbox,
  isMarked,
  markNote,
}: {
  checkbox: ReactNode
  isMarked: boolean
  markNote: string | null
  line: UndecidedLine
  trialCount: number
  /** Set on a settled line, which is dimmed apart from its controls. */
  decision: ListedDecision | null
  isOpen: boolean
  onToggle: (behaviour: string) => void
  controls: ReactNode
}) {
  const dimmed = decision && DIMMED
  const kind = line.kind === "tool" ? "Tool" : "File"
  const KindIcon = line.kind === "tool" ? Wrench : File
  const { pass, uncertain, fail } = line.verdicts
  return (
    <>
      <TableCell
        data-marked={isMarked || undefined}
        className="data-marked:shadow-[inset_3px_0_0_var(--color-accent)]"
      >
        {checkbox}
      </TableCell>
      <TableCell className="h-16 whitespace-normal">
        {/* Names break anywhere, so without a floor the other columns squeeze this one. */}
        <span className="flex min-w-52 items-center gap-3">
          <span
            role="img"
            title={kind}
            aria-label={kind}
            className={cn("text-muted", dimmed)}
          >
            <KindIcon aria-hidden className="size-4" />
          </span>
          <button
            type="button"
            aria-expanded={isOpen}
            onClick={() => onToggle(line.behaviour)}
            className={cn(
              "cursor-pointer rounded-sm text-left break-all whitespace-pre-wrap outline-ring focus-visible:outline-2 focus-visible:outline-offset-4",
              dimmed
            )}
          >
            {line.name}
          </button>
          {isMarked && markNote && <span className="sr-only">{markNote}</span>}
          {decision && (
            <span className="text-xs break-all text-muted">
              {decision.ignored ? "ignored" : printable(decision.check ?? "")}
              {decision.match === "pattern" &&
                decision.behaviour !== line.behaviour &&
                ` by ${printable(decision.behaviour)}`}
            </span>
          )}
        </span>
      </TableCell>
      <TableCell className={cn("text-right", dimmed)}>{line.trials}</TableCell>
      <TableCell className={cn("pl-6", dimmed)}>
        <GradedSplit line={line} trialCount={trialCount} />
      </TableCell>
      {[pass, uncertain, fail].map((count, index) => (
        <TableCell key={index} className={cn(COUNT, "text-muted", dimmed)}>
          {count}
        </TableCell>
      ))}
      <TableCell>
        <span className="flex min-w-20 justify-end gap-2">{controls}</span>
      </TableCell>
    </>
  )
}

/** A line's split bar, as long as its share of the trials, and what the bar leaves out. */
export function GradedSplit({
  line,
  trialCount,
}: {
  line: UndecidedLine
  trialCount: number
}) {
  const { pass, uncertain, fail } = line.verdicts
  return (
    <div className="min-w-32">
      <div
        data-block="blind.row.split-bars"
        style={{ width: `${(line.trials / trialCount) * 100}%` }}
      >
        <SplitBar
          passed={pass}
          undecided={uncertain}
          failed={fail}
          isInLongList
        />
      </div>
      <OtherVerdicts verdicts={line.verdicts} />
    </div>
  )
}

/** The trials the split bar leaves out. */
function OtherVerdicts({ verdicts }: { verdicts: VerdictCounts }) {
  const { error, ungraded } = verdicts
  const otherNames = Object.entries(verdicts).filter(
    ([verdict]) => !COUNTED_APART.has(verdict)
  )
  const notes = [
    error > 0 && gradingErrors(error),
    ungraded > 0 && withoutGrade(ungraded),
    ...otherNames.map(
      ([verdict, count]) => count > 0 && `${count} ${printable(verdict)}`
    ),
  ].filter((note) => note !== false)
  if (notes.length === 0) return null
  return (
    <p className="text-xs whitespace-normal text-muted">{notes.join(" · ")}</p>
  )
}
