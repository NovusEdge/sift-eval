import { useState } from "react"

import { PICK_RANGE, pickable } from "@/composer/pickable"
import { joinLines, linePick } from "@/composer/picks"
import type { ProposalRevision } from "@/lib/api"
import { printableCode } from "@/lib/data/undecided"
import { cn } from "@/lib/utils"

import { countChanges, foldDiff, type NumberedLine } from "./foldDiff"
import { counted } from "./outcomes"
import { Section } from "./parts"

/** Where a line is, for a pick of it. */
type Source = { path: string; revision: number }

export function ProposalDiff({
  files,
  revision,
}: {
  files: ProposalRevision["files"]
  /** The number of the revision, from 1. */
  revision: number
}) {
  return (
    <div className="flex min-w-0 flex-col gap-4">
      {files.map((file) => (
        // A new revision's diff starts folded again.
        <FileDiff
          key={`${file.path}\n${file.diff}`}
          {...file}
          revision={revision}
        />
      ))}
    </div>
  )
}

function FileDiff({
  path,
  diff,
  revision,
}: ProposalRevision["files"][number] & { revision: number }) {
  const source = { path, revision }
  const parts = foldDiff(diff)
  const { added, removed } = countChanges(diff)
  const sizes = [
    added > 0 && `adds ${counted(added, "line")}`,
    removed > 0 && `removes ${counted(removed, "line")}`,
  ].filter(Boolean)
  return (
    <Section title="What changes" detail={[path, sizes.join(", ")].join(" · ")}>
      {parts.length === 0 ? (
        <p className="text-muted">Nothing changes in this file.</p>
      ) : (
        <div
          role="region"
          aria-label={`Changes to ${path}`}
          {...{ [PICK_RANGE]: true }}
          className="overflow-hidden rounded-sm border border-line font-mono text-xs leading-5"
        >
          {parts.map((part, index) =>
            part.kind === "line" ? (
              <Line key={index} {...part} source={source} />
            ) : (
              <UnchangedRun key={index} lines={part.lines} source={source} />
            )
          )}
        </div>
      )}
    </Section>
  )
}

const pickOf = ({ line, number }: NumberedLine, source: Source) =>
  linePick({ ...source, number, text: line.text.replace(/\r$/, "") })

function markOf({ path, revision }: Source, { line, number }: NumberedLine) {
  // A removed line has no number, and its text finds it as well as anything.
  return `line:${path}:${revision}:${number ?? line.text}`
}

function Line({ source, ...numbered }: NumberedLine & { source: Source }) {
  const { line, number } = numbered
  return (
    <div
      {...pickable(markOf(source, numbered), () => pickOf(numbered, source))}
      className={cn(
        "flex gap-4 px-3",
        line.kind === "added" && "bg-pass/15",
        line.kind === "removed" && "bg-fail/15"
      )}
    >
      <span className="w-6 shrink-0 text-right text-muted select-none">
        {number}
      </span>
      <span className="min-w-0 flex-1 wrap-anywhere whitespace-pre-wrap">
        {/* The CR of a CRLF file would otherwise show on every line. */}
        {printableCode(line.text.replace(/\r$/, ""))}
      </span>
    </div>
  )
}

function UnchangedRun({
  lines,
  source,
}: {
  lines: NumberedLine[]
  source: Source
}) {
  const [isOpen, setIsOpen] = useState(false)
  if (isOpen) {
    return lines.map((line) => (
      <Line key={line.number} {...line} source={source} />
    ))
  }
  return (
    <button
      type="button"
      {...pickable(`run:${markOf(source, lines[0])}`, () =>
        joinLines(lines.map((line) => pickOf(line, source)))
      )}
      onClick={() => setIsOpen(true)}
      className="block w-full cursor-pointer bg-raised px-3 py-1 text-left font-sans text-muted outline-ring hover:text-text focus-visible:outline-2 focus-visible:-outline-offset-2"
    >
      {lines.length} unchanged lines
    </button>
  )
}
