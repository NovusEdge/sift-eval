import { describe, expect, it } from "vitest"

import { defaultTiles, parseDashboards, textStore } from "./savedDashboards"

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

describe("textStore", () => {
  it("reads back a refused text until a later one is stored", () => {
    let stored = "old"
    let isFull = true
    const store = textStore(() => ({
      getItem: () => stored,
      setItem: (_, text) => {
        if (isFull) throw new DOMException("full", "QuotaExceededError")
        stored = text
      },
    }))
    expect(store.write("refused")).toBe(false)
    expect(store.read()).toBe("refused")

    isFull = false
    expect(store.write("new")).toBe(true)
    expect(stored).toBe("new")
    stored = "from another tab"
    expect(store.read()).toBe("from another tab")
  })

  it("works without any storage", () => {
    const store = textStore(() => {
      throw new DOMException("blocked", "SecurityError")
    })
    expect(store.read()).toBeNull()
    expect(store.write("text")).toBe(false)
    expect(store.read()).toBe("text")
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
