import { useState } from "react"

import { Button } from "@/components/ui/button"
import { cn } from "@/lib/utils"

import type { DiffLine, DiffLineKind } from "./diffLines"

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

/** The lines of a diff, coloured by kind, the first 2,000 until asked for the rest. */
export function DiffLineList({
  lines,
  label,
}: {
  lines: DiffLine[]
  /** Names the scrolling region, to tell one diff from another. */
  label: string
}) {
  const [showsAll, setShowsAll] = useState(false)
  const shown = showsAll ? lines : lines.slice(0, LINES_AT_FIRST)
  return (
    <>
      {/* Focusable, so that the keyboard can scroll a long line into view. */}
      <div
        role="region"
        aria-label={label}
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
