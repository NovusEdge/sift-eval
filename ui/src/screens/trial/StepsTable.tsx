import { Check, ChevronDown, ChevronRight, X } from "lucide-react"
import {
  type CSSProperties,
  Fragment,
  type KeyboardEvent,
  memo,
  useCallback,
  useState,
} from "react"

import { formatDayTime } from "@/components/sift/format"
import { cn } from "@/lib/utils"
import { firstPart, formatDuration } from "@/screens/failures/trialText"

import { CappedText } from "./CappedText"
import { Counts, DiffFile } from "./DiffFile"
import {
  formatStepDuration,
  lastChanges,
  type TrialStep,
  type Turn,
} from "./trialSteps"

// Chevron, turn, tool, target, status, and time when the trace has one. Each row is its own
// grid, so the tool column takes its width from the longest name, and the open part starts
// under the target.
const COLUMNS =
  "grid grid-cols-[14px_36px_var(--tool)_minmax(0,1fr)_68px] items-center gap-x-3"
const TIMED_COLUMNS =
  "grid-cols-[14px_36px_var(--tool)_minmax(0,1fr)_68px_52px]"
const UNDER_TARGET = "pl-[calc(86px+var(--tool))]"
// One character of the mono face at this size.
const CHARACTER_PX = 7.2
// An MCP tool's name can be far longer than the rest; it is cut, and whole on hover.
const WIDEST_TOOL = 18

// All but the last four parts of an absolute path, so that the closed line keeps its end.
const LONG_PATH =
  /(?<![\w.])(?:[A-Za-z]:)?[\\/](?:[^/\\\s'"]+[\\/])+(?=(?:[^/\\\s'"]+[\\/]){3}[^/\\\s'"]+)/g
// Longer than any line can show, and short enough to lay out quickly.
const CLOSED_LINE = 400

const PREVIEW_LINES = 3
const PREVIEW_CHARACTERS = 300

/** The steps of a trial as a table whose rows open in place. */
// ponytail: every row is drawn; 3,000 take a few seconds. Window them if traces get there.
export function StepsTable({ turns }: { turns: Turn[] }) {
  const [open, setOpen] = useState<ReadonlySet<number>>(new Set())
  const steps = turns.flatMap((turn) => turn.steps)
  const lastChange = lastChanges(steps)
  // Codex and Claude Code record no durations, and a column of blanks would say nothing.
  const isTimed = steps.some((step) => step.ms !== null)
  const widestTool = Math.min(
    WIDEST_TOOL,
    Math.max(5, ...steps.map((step) => step.tool.length))
  )

  const toggle = useCallback((n: number) => {
    setOpen((before) => {
      const next = new Set(before)
      if (!next.delete(n)) next.add(n)
      return next
    })
  }, [])

  function move(event: KeyboardEvent<HTMLDivElement>) {
    const by = { ArrowDown: 1, ArrowUp: -1 }[event.key]
    if (!by) return
    const rows = [
      ...event.currentTarget.querySelectorAll<HTMLElement>("[data-row]"),
    ]
    const at = rows.indexOf(event.target as HTMLElement)
    // Anywhere else, such as inside an open row, the arrows scroll.
    if (at < 0) return
    event.preventDefault()
    rows[at + by]?.focus()
  }

  return (
    <div
      role="group"
      aria-label="Steps"
      onKeyDown={move}
      className="font-mono text-xs"
      style={{ "--tool": `${widestTool * CHARACTER_PX}px` } as CSSProperties}
    >
      <div
        aria-hidden
        className={cn(
          COLUMNS,
          isTimed && TIMED_COLUMNS,
          "sticky top-0 z-10 border-b border-line bg-surface py-1.5 text-muted"
        )}
      >
        <span />
        <span>Turn</span>
        <span>Tool</span>
        <span>Target</span>
        <span>Status</span>
        {isTimed && <span className="text-right">Time</span>}
      </div>
      {turns.map(({ turn, said, steps }, index) => (
        <Fragment key={index}>
          {said.map((text, at) => (
            <p
              key={at}
              className={cn(
                "border-b border-line/60 py-2 pr-3 font-sans text-muted",
                UNDER_TARGET
              )}
            >
              <span className="line-clamp-2 wrap-anywhere">
                {text.slice(0, CLOSED_LINE)}
              </span>
            </p>
          ))}
          {steps.map((step, at) => (
            <Row
              key={step.n}
              step={step}
              turn={at === 0 ? turn : null}
              lastChange={lastChange}
              isTimed={isTimed}
              isOpen={open.has(step.n)}
              onToggle={toggle}
            />
          ))}
        </Fragment>
      ))}
    </div>
  )
}

const Row = memo(function Row({
  step,
  turn,
  lastChange,
  isTimed,
  isOpen,
  onToggle,
}: {
  step: TrialStep
  turn: number | null
  lastChange: Map<string, number>
  isTimed: boolean
  isOpen: boolean
  onToggle: (n: number) => void
}) {
  const closedLine = step.target
    .slice(0, CLOSED_LINE)
    .replace(LONG_PATH, "…/")
    .replaceAll("\n", "  ↵  ")
  const [isOverflowing, setIsOverflowing] = useState(false)
  const measure = useCallback((line: HTMLElement | null) => {
    if (!line) return
    const observer = new ResizeObserver(() =>
      setIsOverflowing(line.scrollWidth > line.clientWidth)
    )
    observer.observe(line)
    return () => observer.disconnect()
  }, [])
  // The closed line does not show the target whole.
  const isCut = isOverflowing || closedLine !== step.target
  const canOpen = step.output !== "" || step.files.length > 0 || isCut
  const Line = canOpen ? "button" : "div"
  const Chevron = isOpen ? ChevronDown : ChevronRight
  const isFlagged = step.flaggedBy !== null

  return (
    <div
      id={`step-${step.n}`}
      className={cn(
        "border-b border-line/60",
        isFlagged && "bg-fail/15",
        isOpen && !isFlagged && "bg-raised/50"
      )}
    >
      <Line
        {...(canOpen && {
          type: "button" as const,
          "data-row": true,
          "aria-expanded": isOpen,
          onClick: () => onToggle(step.n),
        })}
        className={cn(
          COLUMNS,
          isTimed && TIMED_COLUMNS,
          "min-h-7 w-full text-left outline-ring focus-visible:outline-2 focus-visible:-outline-offset-2",
          canOpen && "cursor-pointer",
          isFlagged && "text-fail"
        )}
      >
        <span>
          {canOpen && <Chevron aria-hidden className="size-3.5 text-muted" />}
        </span>
        <span className="text-muted">{turn}</span>
        <span className="truncate" title={step.tool}>
          {step.tool}
        </span>
        <span className="flex min-w-0 items-center gap-3">
          <span ref={measure} className="truncate">
            {closedLine}
          </span>
          {/* The counts are of the run's diff, so they show where the diff does. */}
          {step.files.length === 1 &&
            lastChange.get(step.files[0].path) === step.n && (
              <Counts file={step.files[0]} />
            )}
          {isFlagged && (
            <span className="ml-auto rounded-sm bg-fail px-1.5 text-surface">
              {step.flaggedBy}
            </span>
          )}
        </span>
        <Status status={step.status} exitCode={step.exitCode} />
        {isTimed && (
          <span className="text-right text-muted">
            {step.ms !== null && formatStepDuration(step.ms)}
          </span>
        )}
      </Line>
      {isOpen && canOpen && (
        <div
          className={cn(
            "flex min-w-0 flex-col gap-2 pt-1 pr-3 pb-3",
            UNDER_TARGET
          )}
        >
          {step.at !== null && step.sinceStartMs !== null && (
            <time
              dateTime={step.at}
              title={formatDayTime(step.at, { hasSeconds: true })}
              className="self-start text-muted"
            >
              +{formatDuration(step.sinceStartMs)}
            </time>
          )}
          {step.files.length === 0 && step.target && (
            <CappedText
              text={step.target}
              className={cn("leading-5", isFlagged && "text-fail")}
            />
          )}
          {step.files.map((file) =>
            lastChange.get(file.path) === step.n ? (
              <DiffFile key={file.path} file={file} isInitiallyOpen />
            ) : (
              // A trace does not record what one call changed, so the run's diff is drawn
              // at the last step that changed the file.
              <p key={file.path} className="wrap-anywhere text-muted">
                {file.path} · diff at step {lastChange.get(file.path)}
              </p>
            )
          )}
          {step.output && <Output text={step.output} />}
        </div>
      )}
    </div>
  )
})

function Status({
  status,
  exitCode,
}: {
  status: TrialStep["status"]
  exitCode: number | null
}) {
  if (status === null) return <span />
  if (exitCode !== null && exitCode !== 0) {
    // opencode calls a command that exits non-zero completed, so the colour stays the
    // program's own verdict.
    return (
      <span className={status === "failed" ? "text-fail" : "text-muted"}>
        exit {exitCode}
      </span>
    )
  }
  if (status === "ok") {
    return (
      <span className="flex">
        <Check role="img" aria-label="worked" className="size-4 text-pass" />
      </span>
    )
  }
  return (
    <span className="flex items-center gap-1 text-fail">
      <X aria-hidden className="size-4" />
      failed
    </span>
  )
}

/** The first lines of a call's output, and the rest behind a fold. */
function Output({ text }: { text: string }) {
  const [isOpen, setIsOpen] = useState(false)
  const lines = firstPart(text).shown.split("\n")
  const preview = lines
    .slice(0, PREVIEW_LINES)
    .join("\n")
    .slice(0, PREVIEW_CHARACTERS)
  const hidden = text.trimEnd().split("\n").length - PREVIEW_LINES
  const hasMore = preview.length < text.length
  const Chevron = isOpen ? ChevronDown : ChevronRight
  const more =
    hidden > 0
      ? `${hidden.toLocaleString("en-US")} more line${hidden === 1 ? "" : "s"}`
      : "more"
  return (
    <div className="border-l-2 border-line pl-3 leading-5 text-muted">
      {isOpen ? (
        // Focusable, so that the keyboard can scroll it.
        <div
          role="region"
          aria-label="Output of the step"
          tabIndex={0}
          className="max-h-80 overflow-y-auto outline-ring focus-visible:outline-2"
        >
          <CappedText text={text} />
        </div>
      ) : (
        <pre className="line-clamp-3 font-mono wrap-anywhere whitespace-pre-wrap">
          {preview}
        </pre>
      )}
      {hasMore && (
        <button
          type="button"
          aria-expanded={isOpen}
          onClick={() => setIsOpen(!isOpen)}
          className="flex cursor-pointer items-center gap-1 rounded-sm text-accent outline-ring focus-visible:outline-2"
        >
          <Chevron aria-hidden className="size-3.5" />
          {isOpen ? "less" : more}
        </button>
      )}
    </div>
  )
}
