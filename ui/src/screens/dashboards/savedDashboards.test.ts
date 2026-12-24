import { describe, expect, it } from "vitest"

import { defaultTiles, parseDashboards, storeByEval } from "./savedDashboards"

const TILES = defaultTiles(["careful", "default", "fast", "slow"])
const SAVED = {
  version: 1,
  selectedId: "two",
  dashboards: [
    { id: "one", name: "One", tiles: TILES },
    { id: "two", name: "Two", tiles: [] },
  ],
}

const parse = (saved: unknown) => parseDashboards(JSON.stringify(saved))
const parseTiles = (tiles: unknown[]) =>
  parse({ ...SAVED, dashboards: [{ id: "one", name: "One", tiles }] })
    ?.dashboards[0].tiles

describe("parseDashboards", () => {
  it("reads back what was saved", () => {
    const { selectedId, dashboards } = SAVED
    expect(parse(SAVED)).toEqual({ selectedId, dashboards })
  })

  it("loads a radar tile again", () => {
    const content = {
      kind: "chart",
      chart: { type: "radar", measure: "pass-rate", grouping: "task" },
    }
    const tile = { id: "radar", x: 0, y: 0, w: 6, h: 5, content }
    expect(parseTiles([tile])).toEqual([tile])
  })

  it.each([
    ["nothing", null],
    ["text that is not JSON", '{"version":1,'],
    ["a bare value", "3"],
    ["another version", JSON.stringify({ ...SAVED, version: 0 })],
    ["dashboards that are not a list", '{"version":1,"dashboards":{}}'],
    ["no usable dashboard", '{"version":1,"dashboards":[null,{"id":1}]}'],
  ])("gives null for %s", (_, text) => {
    expect(parseDashboards(text)).toBeNull()
  })

  it("gives null when no tile of the only dashboard is usable", () => {
    expect(parseTiles([{ id: "a" }, null])).toBeUndefined()
    expect(parseTiles([])).toEqual([])
  })

  it("selects the first dashboard when the selected one is gone", () => {
    expect(parse({ ...SAVED, selectedId: "gone" })?.selectedId).toBe("one")
  })

  it("leaves out only the tiles it cannot use", () => {
    const [line, config] = TILES
    const chart = { type: "line", measure: "pass-rate", grouping: "task" }
    const kept = parseTiles([
      line,
      null,
      { ...config, x: 11 },
      { ...config, h: 0.5 },
      { ...config, content: { kind: "clock" } },
      { ...config, id: "impossible", content: { kind: "chart", chart } },
      { ...config, id: line.id },
      config,
    ])
    expect(kept).toEqual([line, config])
  })
})

describe("storeByEval", () => {
  it("keeps the dashboards of two evals apart", () => {
    const texts = new Map<string, string>()
    const storage = {
      getItem: (key: string) => texts.get(key) ?? null,
      setItem: (key: string, text: string) => void texts.set(key, text),
    }
    const storeOf = storeByEval(() => storage)
    storeOf("one").write("dashboards of one")
    expect(storeOf("two").read()).toBeNull()
    storeOf("two").write("dashboards of two")
    // A new page, which holds nothing but the storage.
    expect(storeByEval(() => storage)("one").read()).toBe("dashboards of one")
  })

  it("keeps a refused text for as long as the page is open", () => {
    const storeOf = storeByEval(() => {
      throw new DOMException("blocked", "SecurityError")
    })
    storeOf("one").write("refused")
    expect(storeOf("one").read()).toBe("refused")
    expect(storeOf("two").read()).toBeNull()
  })
})

describe("defaultTiles", () => {
  it("overlaps no tiles, however many configs there are", () => {
    const tiles = defaultTiles(["a", "b", "c", "d", "e", "f", "g"])
    const cells = tiles.flatMap(({ x, y, w, h }) =>
      Array.from(
        { length: w * h },
        (_, i) => `${x + (i % w)},${y + Math.floor(i / w)}`
      )
    )
    expect(new Set(cells).size).toBe(cells.length)
  })
})
