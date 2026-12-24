import { freePlace } from "./arrange"
import type { Dashboard, DashboardTile } from "./savedDashboards"

/** Which configs a dashboard is about. */
export type Scope = {
  /** Terms separated by commas; a config is matched by a name that contains any of them. */
  match: string
  /** Out of the scope even where they match or are in `included`. */
  leftOut: string[]
  /** In the scope even where they do not match. */
  included: string[]
}

export const NO_SCOPE: Scope = { match: "", leftOut: [], included: [] }

/**
 * The configs the scope is about, with those left out of it. Without a term, that is the
 * included ones, or every config while none is included.
 */
export function listedConfigs(
  { match, included }: Scope,
  configs: readonly string[]
): string[] {
  const terms = match
    .split(",")
    .map((term) => term.trim().toLowerCase())
    .filter(Boolean)
  if (terms.length === 0 && included.length === 0) return [...configs]
  return configs.filter(
    (config) =>
      included.includes(config) ||
      terms.some((term) => config.toLowerCase().includes(term))
  )
}

export const coveredConfigs = (
  scope: Scope,
  configs: readonly string[]
): string[] =>
  listedConfigs(scope, configs).filter(
    (config) => !scope.leftOut.includes(config)
  )

export const leaveOut = (scope: Scope, config: string): Scope => ({
  ...scope,
  leftOut: [...scope.leftOut, config],
})

export const putBack = (scope: Scope, config: string): Scope => ({
  ...scope,
  leftOut: scope.leftOut.filter((other) => other !== config),
})

export const include = (scope: Scope, config: string): Scope => ({
  ...putBack(scope, config),
  included: [...scope.included, config],
})

/** False for a text of commas and spaces, which narrows nothing. */
export const hasTerm = (match: string) =>
  match.replaceAll(",", "").trim() !== ""

/**
 * The scope with the config moved on or off the dashboard. An added config that is moved off
 * stays in `included`: without a text, emptying that list would cover every config.
 */
export function toggle(
  scope: Scope,
  config: string,
  configs: readonly string[]
): Scope {
  if (coveredConfigs(scope, configs).includes(config)) {
    return leaveOut(scope, config)
  }
  const restored = putBack(scope, config)
  return listedConfigs(restored, configs).includes(config)
    ? restored
    : include(restored, config)
}

/** Why a config is on the dashboard or off it, where the text does not already say. */
export function scopeNote(
  scope: Scope,
  config: string,
  configs: readonly string[]
): "added" | "left out" | null {
  if (!coveredConfigs(scope, configs).includes(config)) {
    return listedConfigs(scope, configs).includes(config) ? "left out" : null
  }
  const isMatched =
    hasTerm(scope.match) &&
    listedConfigs({ ...NO_SCOPE, match: scope.match }, configs).includes(config)
  return scope.included.includes(config) && !isMatched ? "added" : null
}

const configOf = ({ content }: DashboardTile) =>
  content.kind === "config" ? content.config : null

/**
 * The tiles a dashboard draws: its saved ones without the config tiles outside its scope,
 * and, where it has `scopeTiles`, a config tile for each covered config that has none.
 */
export function shownTiles(
  { tiles, scope, scopeTiles }: Omit<Dashboard, "id" | "name">,
  covered: readonly string[]
): DashboardTile[] {
  const shown = scope
    ? tiles.filter((tile) => {
        const config = configOf(tile)
        return config === null || covered.includes(config)
      })
    : tiles
  if (!scopeTiles) return shown
  const present = new Set([...shown.map(configOf), ...scopeTiles.removed])
  return covered
    .filter((config) => !present.has(config))
    .reduce((placed, config) => {
      const size = { w: 4, h: 2 }
      const content = { kind: "config", config } as const
      const id = `scope-${config}`
      return [...placed, { id, ...freePlace(placed, size.w), ...size, content }]
    }, shown)
}

/**
 * What to save after `next` replaced the shown tiles: the hidden tiles are kept, and a
 * config whose tile was removed is not given one again.
 */
export function withShownTiles(
  dashboard: Dashboard,
  covered: readonly string[],
  next: DashboardTile[]
): Pick<Dashboard, "tiles" | "scopeTiles"> {
  const before = shownTiles(dashboard, covered)
  const shownIds = new Set(before.map(({ id }) => id))
  const hidden = dashboard.tiles.filter(({ id }) => !shownIds.has(id))
  const tiles = [...next, ...hidden]
  const { scopeTiles } = dashboard
  if (!scopeTiles) return { tiles }
  const kept = new Set(next.map(({ id }) => id))
  const removed = before
    .filter(({ id }) => !kept.has(id))
    .flatMap((tile) => configOf(tile) ?? [])
  return { tiles, scopeTiles: { removed: [...scopeTiles.removed, ...removed] } }
}
