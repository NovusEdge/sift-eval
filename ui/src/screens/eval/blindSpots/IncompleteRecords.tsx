import { printable, type UndecidedLine } from "@/lib/data/undecided"
import { cn } from "@/lib/utils"

import { Warning } from "../../failures/Warning"
import type { ReactNode } from "react"

/** What no decision can cover: trials with an incomplete record, and what no record holds. */
export function IncompleteRecords({
  lines,
  incompleteDirs,
  ignoreGlobs,
  openBehaviour,
  onToggle,
  renderEvidence,
}: {
  /** One per reason. */
  lines: UndecidedLine[]
  /** Run folders without a `run.json`. */
  incompleteDirs: number
  ignoreGlobs: string[]
  openBehaviour: string | null
  onToggle: (behaviour: string) => void
  renderEvidence: (line: UndecidedLine) => ReactNode
}) {
  const hasNothing =
    lines.length === 0 && incompleteDirs === 0 && ignoreGlobs.length === 0
  if (hasNothing) return null
  const openLine = lines.find((line) => line.behaviour === openBehaviour)

  return (
    <section
      aria-label="Incomplete records"
      className="flex flex-col gap-3 rounded-sm border border-dashed border-line px-6 py-4 text-sm"
    >
      <div className="flex flex-wrap items-center gap-x-10 gap-y-3">
        <h2>
          <Warning>Incomplete records</Warning>
        </h2>
        {lines.map((line) => (
          <button
            key={line.behaviour}
            type="button"
            aria-expanded={line === openLine}
            onClick={() => onToggle(line.behaviour)}
            className={cn(
              "flex cursor-pointer gap-2 rounded-sm text-left text-muted outline-ring focus-visible:outline-2 focus-visible:outline-offset-4",
              line === openLine && "text-text"
            )}
          >
            <b className="font-mono text-text">{line.trials}</b>
            <span className="break-all whitespace-pre-wrap">{line.name}</span>
          </button>
        ))}
      </div>
      {openLine && renderEvidence(openLine)}
      {incompleteDirs > 0 && (
        <p className="text-muted">
          {incompleteDirs === 1
            ? "1 run folder has"
            : `${incompleteDirs} run folders have`}{" "}
          no run.json
        </p>
      )}
      {ignoreGlobs.length > 0 && (
        <p className="text-muted">
          ignore_globs keep these files out of every record:{" "}
          <span className="font-mono break-all whitespace-pre-wrap">
            {ignoreGlobs.map(printable).join(", ")}
          </span>
        </p>
      )}
    </section>
  )
}
