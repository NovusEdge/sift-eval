import { describe, expect, it } from "vitest"

import { countChanges, foldDiff } from "./foldDiff"

const unified = (...body: string[]) =>
  ["--- g.toml", "+++ g.toml", "@@ -1 +1 @@", ...body].join("\n")

const context = (count: number, from = 1) =>
  Array.from({ length: count }, (_, i) => ` line ${from + i}`)

describe("foldDiff", () => {
  it("shows three lines around a change and folds the rest", () => {
    const parts = foldDiff(
      unified(...context(10), "+new", ...context(10, 11))
    ).map((part) =>
      part.kind === "fold" ? part.lines.length : part.line.text.trim()
    )
    expect(parts).toEqual([
      7,
      "line 8",
      "line 9",
      "line 10",
      "+new",
      "line 11",
      "line 12",
      "line 13",
      7,
    ])
  })

  it("numbers lines of the new file, and none for a removed one", () => {
    const parts = foldDiff(unified(" a", "-b", "+c", " d"))
    expect(
      parts.map((part) => (part.kind === "line" ? part.number : "fold"))
    ).toEqual([1, null, 2, 3])
  })

  it("counts lines that look like a header as changes", () => {
    const diff = unified("---- a rule", "++++ b")
    expect(countChanges(diff)).toEqual({ added: 1, removed: 1 })
  })

  it("does not fold a single line, which a button would not shorten", () => {
    const parts = foldDiff(unified("+x", ...context(4), "+y"))
    expect(parts.every((part) => part.kind === "line")).toBe(true)
  })

  it("drops the empty line that stands for the file's last newline", () => {
    expect(foldDiff(unified("+x", " "))).toHaveLength(1)
  })

  it("is empty when nothing changes", () => {
    expect(foldDiff("")).toEqual([])
  })
})
