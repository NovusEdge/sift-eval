import { ChevronDown, ChevronRight } from "lucide-react"
import { useId, useState } from "react"

import { pickable } from "@/composer/pickable"
import { trialGroupPick, trialKey, trialPick } from "@/composer/picks"
import { Link, trialPath } from "@/lib/route"
import { cn } from "@/lib/utils"

import { changeWords } from "./outcomes"
import { LINK } from "./parts"
import { type Passes, type TaskRow, trialsByConfig } from "./rows"

// The bar and the number of changes go first when the column is narrow.
const WITH_PASSES =
  "grid grid-cols-[minmax(0,1fr)_auto_1rem] gap-3 px-3 @xl:grid-cols-[9.5rem_minmax(0,1fr)_8rem_4rem_1rem] @xl:gap-5 @xl:px-4"
const CHANGES_ONLY =
  "grid grid-cols-[minmax(0,1fr)_4rem_1rem] gap-3 px-3 @xl:gap-5 @xl:px-4"

/** The tasks with changed verdicts. A row opens to the changed trials of each config. */
export function TaskChangeTable({ rows }: { rows: TaskRow[] }) {
  // A preview counts the passes of all its tasks or of none.
  const hasPasses = rows.every((row) => row.passes)
  const columns = hasPasses ? WITH_PASSES : CHANGES_ONLY
  return (
    <div className="@container overflow-clip rounded-xl border border-line">
      <div aria-hidden className={cn(columns, "py-2 text-xs text-muted")}>
        <span>task</span>
        {hasPasses && (
          <>
            <span className="hidden @xl:block">passes kept and lost</span>
            <span className="text-right">passes</span>
          </>
        )}
        <span className={cn("text-right", hasPasses && "hidden @xl:block")}>
          changed
        </span>
        <span />
      </div>
      {rows.map((row) => (
        <Row key={row.task} row={row} columns={columns} />
      ))}
    </div>
  )
}

function Row({ row, columns }: { row: TaskRow; columns: string }) {
  const [isOpen, setIsOpen] = useState(false)
  const panel = useId()
  const { task, changes, passes } = row
  const Chevron = isOpen ? ChevronDown : ChevronRight
  return (
    <div className="border-t border-line last:[&>button:only-child]:rounded-b-[calc(var(--radius-xl)-1px)]">
      <button
        type="button"
        // The words are in these ids because another revision can say something else.
        {...pickable(`changes:${task}:${changedWords(row)}`, () =>
          trialGroupPick(task, changes, changedWords(row))
        )}
        aria-expanded={isOpen}
        aria-controls={isOpen ? panel : undefined}
        aria-label={`${task}: ${changedWords(row)}`}
        onClick={() => setIsOpen(!isOpen)}
        className={cn(
          columns,
          "w-full cursor-pointer items-center py-3 text-left font-mono outline-ring hover:bg-raised focus-visible:outline-2 focus-visible:-outline-offset-2"
        )}
      >
        <span className="min-w-0 wrap-anywhere">{task}</span>
        {passes && (
          <>
            <PassBar passes={passes} />
            <span className="text-right whitespace-nowrap">
              {passes.before} → {passes.after}{" "}
              <span className="text-muted">of {passes.compared}</span>
            </span>
          </>
        )}
        <span className={cn("text-right", passes && "hidden @xl:block")}>
          {changes.length}
        </span>
        <Chevron aria-hidden className="size-4 text-muted" />
      </button>
      {isOpen && (
        <ul
          id={panel}
          className="flex flex-wrap gap-x-6 gap-y-2 bg-raised px-4 py-3 font-mono text-xs text-muted"
        >
          {trialsByConfig(changes).map(({ config, changes: ofConfig }) => (
            <li key={config} className="flex flex-wrap items-baseline gap-2">
              <span className="wrap-anywhere">{config}</span>
              {ofConfig.map((change, index) => {
                const move = changeWords(change)
                const isPassToFail =
                  change.before === "pass" && change.after === "fail"
                return (
                  <Link
                    key={change.trial_id}
                    {...pickable(`change:${trialKey(change)}:${move}`, () =>
                      trialPick(change, move)
                    )}
                    to={trialPath(task, config, change.trial_id)}
                    aria-label={`${config}, trial ${index + 1}, ${move}`}
                    className={cn(LINK, "min-w-4 text-center text-text")}
                  >
                    {index + 1}
                    {!isPassToFail && ` (${move})`}
                  </Link>
                )
              })}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

function changedWords({ changes, passes }: TaskRow): string {
  const changed = `${changes.length} changed`
  if (!passes) return changed
  return `passes ${passes.before} to ${passes.after} of ${passes.compared}, ${changed}`
}

/** Of the compared trials: the passes that stay, those lost and those gained. */
function PassBar({ passes }: { passes: Passes }) {
  const width = (count: number) => ({
    width: `${(count / passes.compared) * 100}%`,
  })
  return (
    <span
      aria-hidden
      className="hidden h-2 overflow-hidden rounded-xs bg-line @xl:flex"
    >
      <span className="bg-pass" style={width(passes.before - passes.lost)} />
      <span className="bg-fail" style={width(passes.lost)} />
      {/* Striped, so that a gained pass differs from a kept one without colour. */}
      <span
        className="bg-[repeating-linear-gradient(135deg,var(--color-pass)_0_2px,transparent_2px_4px)]"
        style={width(passes.gained)}
      />
    </span>
  )
}
