import type { ChartDefinition } from "./chartDefinition"
import {
  type Dashboard,
  type DashboardTile,
  defaultTiles,
} from "./savedDashboards"
import { NO_SCOPE } from "./scope"

export const TEMPLATE_NAMES = {
  overview: "Overview",
  family: "One family",
  "head-to-head": "Head to head",
  "one-config": "One config",
  blank: "Blank",
} as const

export type TemplateChoice =
  | { template: "overview" }
  | { template: "family"; match: string }
  | { template: "head-to-head"; configs: [string, string] }
  | { template: "one-config"; config: string }
  | { template: "blank" }

const RATE_OVER_BATCHES: ChartDefinition = {
  type: "line",
  measure: "pass-rate",
  grouping: "batch",
}
const BY_TASK: ChartDefinition = {
  type: "grid",
  measure: "pass-rate",
  grouping: "task",
  secondGrouping: "config",
}
const RADAR: ChartDefinition = {
  type: "radar",
  measure: "pass-rate",
  grouping: "task",
}
const COST: ChartDefinition = {
  type: "scatter",
  measure: "pass-rate",
  grouping: "config",
  secondMeasure: "average-cost",
}

type Place = [x: number, y: number, w: number, h: number]

const tile = (
  id: string,
  [x, y, w, h]: Place,
  content: DashboardTile["content"]
): DashboardTile => ({ id, x, y, w, h, content })

const chartTile = (id: string, place: Place, chart: ChartDefinition) =>
  tile(id, place, { kind: "chart", chart })

const only = (...included: string[]) => ({ ...NO_SCOPE, included })

/**
 * A new dashboard, without its id. Where it has `scopeTiles`, a config tile it does not place
 * itself is added by `shownTiles`.
 */
export function fromTemplate(
  choice: TemplateChoice,
  { configs, count }: { configs: readonly string[]; count: number }
): Omit<Dashboard, "id"> {
  const scopeTiles = { removed: [] }
  switch (choice.template) {
    case "overview":
      return { name: "Overview", tiles: defaultTiles(configs) }
    case "blank":
      return { name: `Dashboard ${count + 1}`, tiles: [] }
    case "family": {
      const match = choice.match.trim()
      return {
        name: match,
        scope: { ...NO_SCOPE, match },
        scopeTiles,
        tiles: [
          chartTile("pass-rate", [0, 0, 12, 5], RATE_OVER_BATCHES),
          chartTile("by-task", [0, 5, 12, 8], BY_TASK),
          chartTile("cost", [0, 13, 6, 4], COST),
          tile("consistency", [6, 13, 6, 4], { kind: "consistency" }),
        ],
      }
    }
    case "head-to-head": {
      const [first, second] = choice.configs
      return {
        name: `${first} vs ${second}`,
        scope: only(first, second),
        scopeTiles,
        tiles: [
          chartTile("radar", [0, 0, 6, 6], RADAR),
          chartTile("pass-rate", [6, 0, 6, 6], RATE_OVER_BATCHES),
          tile("first", [0, 6, 6, 2], { kind: "config", config: first }),
          tile("second", [6, 6, 6, 2], { kind: "config", config: second }),
        ],
      }
    }
    case "one-config": {
      const { config } = choice
      return {
        name: config,
        scope: only(config),
        scopeTiles,
        tiles: [
          tile("config", [0, 0, 12, 2], { kind: "config", config }),
          chartTile("pass-rate", [0, 2, 12, 5], RATE_OVER_BATCHES),
          chartTile("by-task", [0, 7, 12, 8], BY_TASK),
        ],
      }
    }
  }
}
