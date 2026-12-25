import { ChevronDown, ChevronRight } from "lucide-react"
import { useState } from "react"

import { DiffLineList } from "@/screens/failures/DiffLineList"

import type { FileDiff } from "./trialSteps"

export function Counts({
  file,
}: {
  file: Pick<FileDiff, "added" | "removed">
}) {
  return (
    <span className="font-mono whitespace-nowrap">
      <span className="text-pass">+{file.added}</span>{" "}
      <span className="text-fail">-{file.removed}</span>
    </span>
  )
}

/** One file's part of a diff, under its path. */
export function DiffFile({
  file,
  isInitiallyOpen,
}: {
  file: FileDiff
  isInitiallyOpen: boolean
}) {
  const [isOpen, setIsOpen] = useState(isInitiallyOpen)
  const Chevron = isOpen ? ChevronDown : ChevronRight
  return (
    <div className="flex min-w-0 flex-col gap-2">
      <button
        type="button"
        aria-expanded={isOpen}
        onClick={() => setIsOpen(!isOpen)}
        className="flex cursor-pointer items-center gap-2 self-start rounded-sm text-left font-mono text-xs outline-ring focus-visible:outline-2"
      >
        <Chevron aria-hidden className="size-3.5 shrink-0 text-muted" />
        <span className="wrap-anywhere">{file.path}</span>
        <Counts file={file} />
      </button>
      {isOpen && <DiffLineList lines={file.lines} label={file.path} />}
    </div>
  )
}
