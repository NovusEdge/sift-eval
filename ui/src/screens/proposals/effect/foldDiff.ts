import { type DiffLine, diffLines } from "@/screens/failures/diffLines"

const LINES_AROUND_A_CHANGE = 3

export type NumberedLine = {
  line: DiffLine
  /** Its line in the new file, null for a removed one. */
  number: number | null
  /** Its place among the diff's lines, from 0. */
  at: number
}

export type DiffPart =
  ({ kind: "line" } & NumberedLine) | { kind: "fold"; lines: NumberedLine[] }

/**
 * The lines of the server's diff, which has one hunk with the whole file as context and no
 * "diff --git" line, so `diffLines` reads its two file names as headers.
 */
function fileLines(diff: string): NumberedLine[] {
  const lines = diffLines(diff).filter(({ kind }) =>
    ["added", "removed", "context"].includes(kind)
  )
  // A file that ends in a newline has an empty last line, which is no line to a reader.
  const last = lines.at(-1)
  if (last?.kind === "context" && last.text === " ") lines.pop()
  let number = 0
  return lines.map((line, at) => ({
    line,
    number: line.kind === "removed" ? null : ++number,
    at,
  }))
}

export function countChanges(diff: string) {
  const lines = fileLines(diff)
  return {
    added: lines.filter(({ line }) => line.kind === "added").length,
    removed: lines.filter(({ line }) => line.kind === "removed").length,
  }
}

/** The changed lines with those around them; each longer unchanged run is one part. */
export function foldDiff(diff: string): DiffPart[] {
  const lines = fileLines(diff)
  const isNearChange = lines.map(() => false)
  lines.forEach(({ line }, index) => {
    if (line.kind === "context") return
    const end = index + LINES_AROUND_A_CHANGE
    for (let i = index - LINES_AROUND_A_CHANGE; i <= end; i++) {
      if (i >= 0 && i < lines.length) isNearChange[i] = true
    }
  })
  if (!isNearChange.includes(true)) return []

  const parts: DiffPart[] = []
  let hidden: NumberedLine[] = []
  const endRun = () => {
    // A button in place of one line saves nothing.
    if (hidden.length > 1) parts.push({ kind: "fold", lines: hidden })
    else
      parts.push(...hidden.map((line) => ({ kind: "line" as const, ...line })))
    hidden = []
  }
  lines.forEach((line, index) => {
    if (!isNearChange[index]) {
      hidden.push(line)
      return
    }
    endRun()
    parts.push({ kind: "line", ...line })
  })
  endRun()
  return parts
}
