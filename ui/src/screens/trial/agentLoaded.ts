import type { RunRecord } from "@/lib/api"

/** `run.agent.loaded` as the bundled Claude Code runner reports it; the API types it as open. */
export type Loaded = {
  plugins?: string[]
  mcp_servers?: string[]
  skills?: string[]
  hooks_run?: number
}

export const loadedOf = (run: RunRecord) =>
  (run.agent?.loaded ?? null) as Loaded | null

export const LOADED_LISTS = [
  ["plugins", "plugins", "plugins"],
  ["mcp_servers", "MCP", "MCP servers"],
  ["skills", "skills", "skills"],
] as const

/** One count each, for the line that opens the lists. */
export function loadedCounts(loaded: Loaded): string[] {
  return [
    ...LOADED_LISTS.map(
      ([key, short]) => `${loaded[key]?.length ?? "?"} ${short}`
    ),
    `${loaded.hooks_run ?? "?"} hooks`,
  ]
}

const SHOWN_NAMES = 8

/** A long list is cut, but never to hide a single name: "1 more" takes the room the name would. */
export function cappedNames(names: string[]) {
  const shown =
    names.length > SHOWN_NAMES + 1 ? names.slice(0, SHOWN_NAMES) : names
  return { shown, hidden: names.length - shown.length }
}
