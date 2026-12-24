import { useMemo, useSyncExternalStore } from "react"

import { textStore } from "@/lib/settings"

import { GRID_COLUMNS, MAX_TILE_ROWS, type Placed } from "./arrange"
import {
  CHART_TYPES,
  type ChartDefinition,
  GROUPINGS,
  MEASURES,
  unavailableReason,
  withType,
} from "./chartDefinition"
import type { Scope } from "./scope"

const VERSION = 1
// Moving a tile tries one row after another, so an absurd row in the saved text would hang it.
const MAX_ROW = 1000

/** A chart, or one of the two Overview tiles that no measure and grouping give. */
export type TileContent =
  | { kind: "chart"; chart: ChartDefinition }
  | { kind: "config"; config: string }
  | { kind: "consistency" }

export type DashboardTile = Placed & { content: TileContent }

export type Dashboard = {
  id: string
  name: string
  tiles: DashboardTile[]
  /** Absent where the dashboard is about every config. */
  scope?: Scope
  /** Present where each config in scope gets a tile; `removed` are those taken away. */
  scopeTiles?: { removed: string[] }
}

/** `selectedId` always names one of the dashboards, and there is at least one. */
export type Dashboards = { selectedId: string; dashboards: Dashboard[] }

export const minTileSize = ({ kind }: TileContent) =>
  kind === "config" ? { w: 3, h: 2 } : { w: 3, h: 3 }

export function newTileSize(content: TileContent) {
  if (content.kind === "config") return { w: 4, h: 2 }
  // The bars by check have a note under them, which leaves four checks no room in 4 rows. A
  // radar is round and has a legend above it, so 4 rows leave it too small to read.
  const isTall =
    content.kind === "chart" &&
    (content.chart.grouping === "check" || content.chart.type === "radar")
  return { w: 6, h: isTall ? 5 : 4 }
}

/** Overview's tiles: up to three configs beside the line, and any more below the charts. */
export function defaultTiles(configs: readonly string[]): DashboardTile[] {
  const BESIDE_LINE = 3
  const configTiles = configs.map((config, index): DashboardTile => {
    const below = index - BESIDE_LINE
    const place =
      below < 0
        ? { x: 8, y: 2 * index }
        : { x: 4 * (below % 3), y: 10 + 2 * Math.floor(below / 3) }
    const content = { kind: "config", config } as const
    return { id: `config-${index}`, ...place, w: 4, h: 2, content }
  })
  return [
    {
      id: "pass-rate",
      ...{ x: 0, y: 0, w: 8, h: 6 },
      content: {
        kind: "chart",
        chart: { type: "line", measure: "pass-rate", grouping: "batch" },
      },
    },
    ...configTiles,
    {
      id: "cost",
      ...{ x: 0, y: 6, w: 6, h: 4 },
      content: {
        kind: "chart",
        chart: {
          type: "scatter",
          measure: "pass-rate",
          grouping: "config",
          secondMeasure: "average-cost",
        },
      },
    },
    {
      id: "consistency",
      ...{ x: 6, y: 6, w: 6, h: 4 },
      content: { kind: "consistency" },
    },
  ]
}

/**
 * What is saved in this browser for the eval, or the default dashboard while nothing readable
 * is. `evalName` is the summary's `suite`, null until that is loaded; nothing can be saved
 * before.
 */
export function useDashboards(
  evalName: string | null,
  defaults: DashboardTile[]
) {
  const store = evalName === null ? null : storeOf(evalName)
  const stored = useSyncExternalStore(subscribe, () => store?.read() ?? null)
  const saved = useMemo(
    (): Dashboards =>
      parseDashboards(stored) ?? {
        selectedId: "default",
        dashboards: [{ id: "default", name: "Default", tiles: defaults }],
      },
    [stored, defaults]
  )

  /** False when the browser refused; the change then lasts until the page is reloaded. */
  function save(dashboards: Dashboards): boolean {
    if (!store) return false
    store.write(JSON.stringify({ version: VERSION, ...dashboards }))
    // The browser sends this event to other tabs only.
    window.dispatchEvent(new StorageEvent("storage"))
    return store.isStored()
  }
  return { saved, save }
}

/** Every eval that one `sift serve` offers has the same origin, and so the same storage. */
export function storeByEval(
  getStorage: () => Pick<Storage, "getItem" | "setItem">
) {
  // Kept, because a store holds the text that the browser refused.
  const stores = new Map<string, ReturnType<typeof textStore>>()
  return (evalName: string) => {
    const store =
      stores.get(evalName) ??
      textStore(`sift.dashboards.${evalName}`, getStorage)
    stores.set(evalName, store)
    return store
  }
}

const storeOf = storeByEval(() => localStorage)

function subscribe(onChange: () => void) {
  window.addEventListener("storage", onChange)
  return () => window.removeEventListener("storage", onChange)
}

/**
 * The saved dashboards, or null when the text is missing, unreadable or of another version.
 * A single tile or dashboard that cannot be used is left out and the rest stay.
 */
export function parseDashboards(text: string | null): Dashboards | null {
  const saved = parseJson(text)
  if (!isRecord(saved) || saved.version !== VERSION) return null
  const dashboards = listOf(saved.dashboards, parseDashboard)
  if (dashboards.length === 0) return null
  const selected = dashboards.find(({ id }) => id === saved.selectedId)
  return { selectedId: (selected ?? dashboards[0]).id, dashboards }
}

function parseJson(text: string | null): unknown {
  try {
    return JSON.parse(text ?? "null")
  } catch {
    return null
  }
}

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null

/** The usable items, without a second one of an id, which would be a second React key. */
function listOf<T extends { id: string }>(
  value: unknown,
  parse: (item: Record<string, unknown>) => T | null
): T[] {
  if (!Array.isArray(value)) return []
  const items = value.flatMap((item) => (isRecord(item) && parse(item)) || [])
  return items.filter(
    ({ id }, index) => items.findIndex((other) => other.id === id) === index
  )
}

function parseDashboard({
  id,
  name,
  tiles: savedTiles,
  scope,
  scopeTiles,
}: Record<string, unknown>): Dashboard | null {
  if (typeof id !== "string" || typeof name !== "string") return null
  if (!Array.isArray(savedTiles)) return null
  const tiles = listOf(savedTiles, parseTile)
  // One left with nothing would look as if its tiles had been removed on purpose.
  if (tiles.length === 0 && savedTiles.length > 0) return null
  const dashboard: Dashboard = { id, name, tiles }
  if (isRecord(scope) && typeof scope.match === "string") {
    dashboard.scope = {
      match: scope.match,
      leftOut: stringsOf(scope.leftOut),
      included: stringsOf(scope.included),
    }
  }
  if (isRecord(scopeTiles)) {
    dashboard.scopeTiles = { removed: stringsOf(scopeTiles.removed) }
  }
  return dashboard
}

const stringsOf = (value: unknown): string[] =>
  Array.isArray(value)
    ? value.filter((item): item is string => typeof item === "string")
    : []

function parseTile({
  id,
  x,
  y,
  w,
  h,
  content: savedContent,
}: Record<string, unknown>): DashboardTile | null {
  const content = parseContent(savedContent)
  if (typeof id !== "string" || !content) return null
  const min = minTileSize(content)
  if (!isWholeNumber(w, min.w, GRID_COLUMNS)) return null
  if (!isWholeNumber(h, min.h, MAX_TILE_ROWS)) return null
  if (!isWholeNumber(x, 0, GRID_COLUMNS - w)) return null
  if (!isWholeNumber(y, 0, MAX_ROW)) return null
  return { id, x, y, w, h, content }
}

const isWholeNumber = (
  value: unknown,
  min: number,
  max: number
): value is number =>
  Number.isSafeInteger(value) &&
  (value as number) >= min &&
  (value as number) <= max

function parseContent(content: unknown): TileContent | null {
  if (!isRecord(content)) return null
  const { kind, config } = content
  if (kind === "consistency") return { kind }
  if (kind === "config" && typeof config === "string") return { kind, config }
  if (kind !== "chart") return null
  const chart = parseChart(content.chart)
  return chart && { kind, chart }
}

function parseChart(chart: unknown): ChartDefinition | null {
  if (!isRecord(chart)) return null
  const type = oneOf(CHART_TYPES, chart.type)
  const measure = oneOf(MEASURES, chart.measure)
  const grouping = oneOf(GROUPINGS, chart.grouping)
  if (!type || !measure || !grouping) return null
  const secondMeasure = oneOf(MEASURES, chart.secondMeasure)
  const secondGrouping = oneOf(GROUPINGS, chart.secondGrouping)
  const parsed = { type, measure, grouping, secondMeasure, secondGrouping }
  // withType drops a second measure or grouping that the type has no use for.
  return unavailableReason(parsed) ? null : withType(parsed, type)
}

const oneOf = <T extends string>(
  options: readonly T[],
  value: unknown
): T | undefined => options.find((option) => option === value)

/** An id that none of the items has. */
export function freshId(prefix: string, items: readonly { id: string }[]) {
  const taken = new Set(items.map(({ id }) => id))
  let number = 1
  while (taken.has(`${prefix}-${number}`)) number += 1
  return `${prefix}-${number}`
}
