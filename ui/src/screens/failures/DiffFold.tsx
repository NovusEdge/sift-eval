import { useMemo, useState } from "react"

import { Button } from "@/components/ui/button"
import { cn } from "@/lib/utils"

import { type DiffLine, type DiffLineKind, diffLines } from "./diffLines"
import { Fold } from "./Fold"
import type { DiffState } from "./trialRecord"
import { Warning } from "./Warning"

const LINE_STYLE: Record<DiffLineKind, string> = {
  file: "pt-3 text-text first:pt-0",
  header: "text-muted",
  hunk: "text-accent",
  added: "bg-pass/15",
  removed: "bg-fail/15",
  context: "text-muted",
}

/** sift keeps diffs of up to 10 MB, which would hold the page up if drawn whole. */
const LINES_AT_FIRST = 2000

export function DiffFold({ diff, state }: { diff: string; state: DiffState }) {
  const lines = useMemo(() => (diff ? diffLines(diff) : []), [diff])
  return (
    <Fold title="Diff" summary={<DiffSummary lines={lines} state={state} />}>
      {diff ? <Lines lines={lines} /> : null}
    </Fold>
  )
}

function DiffSummary({
  lines,
  state,
}: {
  lines: DiffLine[]
  state: DiffState
}) {
  if (state === "not taken") return "no diff was taken"
  if (state !== "complete") return <Warning>{state}</Warning>
  if (lines.length === 0) return "no changes"
  const files = lines.filter((line) => line.kind === "file").length
  return files === 1 ? "1 file" : `${files} files`
}

function Lines({ lines }: { lines: DiffLine[] }) {
  const [showsAll, setShowsAll] = useState(false)
  const shown = showsAll ? lines : lines.slice(0, LINES_AT_FIRST)
  return (
    <>
      {/* Focusable, so that the keyboard can scroll a long line into view. */}
      <div
        role="region"
        aria-label="Diff"
        tabIndex={0}
        className="[scrollbar-width:thin] overflow-x-auto rounded-sm border border-line py-2 font-mono text-xs leading-5 outline-ring focus-visible:outline-2"
      >
        <pre className="w-max min-w-full font-mono">
          {shown.map(({ kind, text }, index) => (
            <div key={index} className={cn("px-3", LINE_STYLE[kind])}>
              {text || " "}
            </div>
          ))}
        </pre>
      </div>
      {shown.length < lines.length && (
        <Button
          variant="outline"
          size="sm"
          className="mt-3"
          onClick={() => setShowsAll(true)}
        >
          Show all {lines.length.toLocaleString("en-US")} lines
        </Button>
      )}
    </>
  )
}
