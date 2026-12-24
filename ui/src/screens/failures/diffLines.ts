export type DiffLineKind =
  "file" | "header" | "hunk" | "added" | "removed" | "context"

export type DiffLine = { kind: DiffLineKind; text: string }

/** A git diff, line by line. Each changed file starts with its one "file" line. */
export function diffLines(diff: string): DiffLine[] {
  let isInHunk = false
  return diff
    .replace(/\n$/, "")
    .split("\n")
    .map((text) => {
      if (text.startsWith("diff --git ")) {
        isInHunk = false
        return { kind: "file", text }
      }
      if (text.startsWith("@@")) {
        isInHunk = true
        return { kind: "hunk", text }
      }
      // "--- a/x" names a file above the first hunk and is a removed "-- a/x" inside one.
      if (!isInHunk) return { kind: "header", text }
      return { kind: kindInHunk(text), text }
    })
}

function kindInHunk(text: string): DiffLineKind {
  if (text.startsWith("+")) return "added"
  if (text.startsWith("-")) return "removed"
  return "context"
}
