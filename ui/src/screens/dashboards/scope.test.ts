import { describe, expect, it } from "vitest"

import { type Dashboard, parseDashboards } from "./savedDashboards"
import {
  coveredConfigs,
  include,
  leaveOut,
  NO_SCOPE,
  putBack,
  scopeNote,
  shownTiles,
  toggle,
  withShownTiles,
} from "./scope"
import { fromTemplate, type TemplateChoice } from "./templates"

const CONFIGS = ["Haiku", "codex-low", "haiku-no-login", "sonnet"]
const haiku = { ...NO_SCOPE, match: "haiku" }

describe("toggle", () => {
  it("leaves out a match, then puts it back", () => {
    const off = toggle(haiku, "Haiku", CONFIGS)
    expect(scopeNote(off, "Haiku", CONFIGS)).toBe("left out")
    expect(toggle(off, "Haiku", CONFIGS)).toEqual(haiku)
  })

  it("adds a config the text does not match", () => {
    const on = toggle(haiku, "sonnet", CONFIGS)
    expect(coveredConfigs(on, CONFIGS)).toContain("sonnet")
    expect(scopeNote(on, "sonnet", CONFIGS)).toBe("added")
  })

  it("does not widen to every config when the last added one goes", () => {
    const one = { ...NO_SCOPE, included: ["sonnet"] }
    const none = toggle(one, "sonnet", CONFIGS)
    expect(coveredConfigs(none, CONFIGS)).toEqual([])
    expect(coveredConfigs(toggle(none, "sonnet", CONFIGS), CONFIGS)).toEqual([
      "sonnet",
    ])
  })
})

describe("coveredConfigs", () => {
  it("matches a part of the name, whatever the case", () => {
    expect(coveredConfigs(haiku, CONFIGS)).toEqual(["Haiku", "haiku-no-login"])
  })

  it("matches any of several terms and skips empty ones", () => {
    const scope = { ...NO_SCOPE, match: " SONNET , codex,, " }
    expect(coveredConfigs(scope, CONFIGS)).toEqual(["codex-low", "sonnet"])
  })

  it("leaves out a match and puts it back", () => {
    const without = leaveOut(haiku, "haiku-no-login")
    expect(coveredConfigs(without, CONFIGS)).toEqual(["Haiku"])
    expect(coveredConfigs(putBack(without, "haiku-no-login"), CONFIGS)).toEqual(
      ["Haiku", "haiku-no-login"]
    )
  })

  it("includes a config that does not match", () => {
    expect(coveredConfigs(include(haiku, "sonnet"), CONFIGS)).toContain(
      "sonnet"
    )
  })

  it("ignores exceptions that name no config", () => {
    const scope = include(leaveOut(haiku, "gone"), "also-gone")
    expect(coveredConfigs(scope, CONFIGS)).toEqual(["Haiku", "haiku-no-login"])
  })

  it("does not widen to every config when the included ones are left out", () => {
    const scope = leaveOut(include(NO_SCOPE, "sonnet"), "sonnet")
    expect(coveredConfigs(scope, CONFIGS)).toEqual([])
  })
})

it("loads a dashboard saved without a scope, and keeps a saved one", () => {
  const old = { id: "a", name: "A", tiles: [] }
  const scoped = { id: "b", name: "B", tiles: [], scope: include(haiku, "x") }
  const text = JSON.stringify({
    version: 1,
    selectedId: "a",
    dashboards: [old, scoped],
  })
  expect(parseDashboards(text)?.dashboards).toEqual([old, scoped])
})

const context = { configs: CONFIGS, count: 1 }
const made = (choice: TemplateChoice) => {
  const dashboard = { id: "d", ...fromTemplate(choice, context) }
  const covered = coveredConfigs(dashboard.scope ?? NO_SCOPE, CONFIGS)
  return { dashboard, covered, tiles: shownTiles(dashboard, covered) }
}
const summary = (choice: TemplateChoice) =>
  made(choice).tiles.map(({ content }) => {
    if (content.kind === "config") return content.config
    if (content.kind === "consistency") return content.kind
    return `${content.chart.type} by ${content.chart.grouping}`
  })

describe("fromTemplate", () => {
  it.each<[string, TemplateChoice, string[]]>([
    [
      "overview",
      { template: "overview" },
      ["line by batch", ...CONFIGS, "scatter by config", "consistency"],
    ],
    [
      "one family",
      { template: "family", match: "haiku" },
      [
        "line by batch",
        "grid by task",
        "scatter by config",
        "consistency",
        "Haiku",
        "haiku-no-login",
      ],
    ],
    [
      "head to head",
      { template: "head-to-head", configs: ["sonnet", "Haiku"] },
      ["radar by task", "line by batch", "sonnet", "Haiku"],
    ],
    [
      "one config",
      { template: "one-config", config: "sonnet" },
      ["sonnet", "line by batch", "grid by task"],
    ],
    ["blank", { template: "blank" }, []],
  ])("makes %s", (_, choice, tiles) => {
    expect(summary(choice)).toEqual(tiles)
  })

  it("overlaps no tiles and survives a save", () => {
    const { dashboard, tiles } = made({ template: "family", match: "o" })
    const cells = tiles.flatMap(({ x, y, w, h }) =>
      Array.from(
        { length: w * h },
        (_, i) => `${x + (i % w)},${y + Math.floor(i / w)}`
      )
    )
    expect(new Set(cells).size).toBe(cells.length)
    const text = JSON.stringify({
      version: 1,
      selectedId: "d",
      dashboards: [{ ...dashboard, tiles }],
    })
    expect(parseDashboards(text)?.dashboards[0].tiles).toEqual(tiles)
  })
})

describe("config tiles of a scope", () => {
  const family = () => made({ template: "family", match: "haiku" })
  const configTiles = (dashboard: Dashboard, match: string) =>
    shownTiles(
      dashboard,
      coveredConfigs({ ...NO_SCOPE, match }, CONFIGS)
    ).flatMap(({ content }) =>
      content.kind === "config" ? content.config : []
    )

  it("follow the scope when it changes", () => {
    const { dashboard, covered, tiles } = family()
    const saved = { ...dashboard, ...withShownTiles(dashboard, covered, tiles) }
    const rescoped = { ...saved, scope: { ...NO_SCOPE, match: "codex" } }
    expect(configTiles(rescoped, "codex")).toEqual(["codex-low"])
    expect(configTiles(saved, "haiku")).toEqual(["Haiku", "haiku-no-login"])
  })

  it("stay removed once removed", () => {
    const { dashboard, covered, tiles } = family()
    const next = tiles.filter(({ id }) => id !== "scope-Haiku")
    const saved = { ...dashboard, ...withShownTiles(dashboard, covered, next) }
    expect(configTiles(saved, "haiku")).toEqual(["haiku-no-login"])
  })
})
