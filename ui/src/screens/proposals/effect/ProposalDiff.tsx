import { useState } from "react"

import type { ProposalRevision } from "@/lib/api"
import { printableCode } from "@/lib/data/undecided"
import { cn } from "@/lib/utils"

import { countChanges, foldDiff, type NumberedLine } from "./foldDiff"
import { counted } from "./outcomes"
import { Section } from "./parts"

export function ProposalDiff({ files }: { files: ProposalRevision["files"] }) {
  return (
    <div className="flex min-w-0 flex-col gap-4">
      {files.map((file) => (
        // A new revision's diff starts folded again.
        <FileDiff key={`${file.path}\n${file.diff}`} {...file} />
      ))}
    </div>
  )
}

function FileDiff({ path, diff }: ProposalRevision["files"][number]) {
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
          className="overflow-hidden rounded-xl border border-line font-mono text-xs leading-5"
        >
          {parts.map((part, index) =>
            part.kind === "line" ? (
              <Line key={index} {...part} />
            ) : (
              <UnchangedRun key={index} lines={part.lines} />
            )
          )}
        </div>
      )}
    </Section>
  )
}

function Line({ line, number }: NumberedLine) {
  return (
    <div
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

function UnchangedRun({ lines }: { lines: NumberedLine[] }) {
  const [isOpen, setIsOpen] = useState(false)
  if (isOpen) {
    return lines.map((line) => <Line key={line.number} {...line} />)
  }
  return (
    <button
      type="button"
      onClick={() => setIsOpen(true)}
      className="block w-full cursor-pointer bg-raised px-3 py-1 text-left font-sans text-muted outline-ring first:rounded-t-[calc(var(--radius-xl)-1px)] last:rounded-b-[calc(var(--radius-xl)-1px)] hover:text-text focus-visible:outline-2 focus-visible:-outline-offset-2"
    >
      {lines.length} unchanged lines
    </button>
  )
}
