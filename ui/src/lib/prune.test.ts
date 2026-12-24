import { describe, expect, it } from "vitest"

import { parseHidden, PRUNE_BLOCKS, styleText, suggestedHidden } from "./prune"

const SOURCES = import.meta.glob<string>(
  ["../**/*.{ts,tsx}", "!../**/*.test.{ts,tsx}", "!./prune.ts"],
  { query: "?raw", import: "default", eager: true }
)

describe("prune switches", () => {
  it("names every block once", () => {
    const names = PRUNE_BLOCKS.map(({ name }) => name)
    expect(new Set(names).size).toBe(names.length)
  })

  it("suggests hiding exactly the blocks marked off", () => {
    expect(suggestedHidden()).toEqual(
      PRUNE_BLOCKS.filter((block) => block.isSuggestedOff).map(
        ({ name }) => name
      )
    )
    expect(suggestedHidden()).toContain("overview.trend")
    expect(suggestedHidden()).not.toContain("overview.table.cost")
  })

  it("writes one rule for each hidden block, and the rules that fill its place", () => {
    expect(styleText(new Set(["shell.moon", "failures.consistency"]))).toBe(
      [
        '[data-block="shell.moon"]{display:none!important}',
        '[data-block="failures.consistency"]{display:none!important}',
        '[data-block="failures.by-check"]{grid-column:1/-1}',
      ].join("\n")
    )
    expect(styleText(new Set())).toBe("")
  })

  it("ignores a stored value it cannot use", () => {
    expect(parseHidden("{not json")).toEqual(new Set())
    expect(parseHidden('"shell.moon"')).toEqual(new Set())
    expect(parseHidden(null)).toEqual(new Set())
    expect(parseHidden('["shell.moon","gone",3]')).toEqual(
      new Set(["shell.moon"])
    )
  })

  it("wires every listed block to an element", () => {
    // A `useIsHidden` call names a block without putting it on anything.
    const source = Object.values(SOURCES)
      .join("\n")
      .replace(/useIsHidden\([^)]*\)/g, "")
    const unwired = PRUNE_BLOCKS.map(({ name }) => name).filter(
      (name) => !source.includes(`"${name}"`)
    )
    expect(unwired).toEqual([])
  })
})
