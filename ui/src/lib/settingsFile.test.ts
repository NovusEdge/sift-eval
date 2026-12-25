import { afterEach, beforeEach, expect, it, vi } from "vitest"

import { textStore, writeListeners } from "./settings"
import { createSettingsFile } from "./settingsFile"

beforeEach(() => vi.useFakeTimers())
afterEach(() => {
  vi.useRealTimers()
  writeListeners.clear()
})

/** The server's side of both documents: a tag per version, and 412 for a stale one. */
function fakeServer(documents: Record<string, object> = {}) {
  const files = new Map<string, { body: object; version: number }>()
  const puts: { url: string; ifMatch: string; body: unknown }[] = []
  const at = (url: string) => {
    const file = files.get(url) ?? { body: documents[url] ?? {}, version: 1 }
    files.set(url, file)
    return file
  }
  const server = {
    puts,
    /** Another browser's save. */
    save(url: string, body: object) {
      files.set(url, { body, version: at(url).version + 1 })
    },
    body: (url: string) => at(url).body,
    /** Set to answer every request with this instead. */
    failure: null as Response | null,
    /** Set to hold back the answer to a GET until it resolves. */
    hold: null as Promise<void> | null,
    async fetch(input: RequestInfo | URL, init?: RequestInit) {
      const url = String(input)
      if (server.failure) return server.failure.clone()
      const file = at(url)
      const tag = `"${file.version}"`
      if (init?.method !== "PUT") {
        const answer = Response.json(file.body, { headers: { ETag: tag } })
        await server.hold
        return answer
      }
      const ifMatch = new Headers(init.headers).get("If-Match") ?? ""
      const body = JSON.parse(String(init.body))
      puts.push({ url, ifMatch, body })
      if (ifMatch !== tag) {
        const refused = { error: "changed", code: "settings_changed" }
        return Response.json(refused, { status: 412 })
      }
      server.save(url, body)
      const saved = { ETag: `"${at(url).version}"` }
      return Response.json({ saved: true }, { headers: saved })
    },
  }
  return server
}

function browser(
  server: ReturnType<typeof fakeServer>,
  stored: Record<string, string> = {}
) {
  const texts = new Map(Object.entries(stored))
  const storage = {
    getItem: (key: string) => texts.get(key) ?? null,
    setItem: (key: string, text: string) => void texts.set(key, text),
  }
  const settingsFile = createSettingsFile({
    fetch: server.fetch,
    getStorage: () => storage,
    announce: () => {},
  })
  writeListeners.add(settingsFile.changed)
  const write = (key: string, text: string) =>
    textStore(key, () => storage).write(text)
  return { settingsFile, texts, write }
}

const quiet = () => vi.advanceTimersByTimeAsync(1000)

const PREFERENCES = "/api/preferences"
const SETTINGS = "/api/evals/shop.api/settings"

it("moves what the browser holds into empty files, readable and once", async () => {
  const server = fakeServer()
  const { settingsFile } = browser(server, {
    "sift.settings": '{"mode":"light"}',
    "sift.sidebarCollapsed": "true",
    "sift.agents.view": "grid",
    "sift.configs.pageSize": "25",
    "sift.cardView.pass-rate.shop.api": '{"range":"7d"}',
    "sift.overviewView.shop.api": "table",
    "sift.eval.layout.shop.api": '{"run":{"x":1,"y":2}}',
    "sift.overviewView.other": "table",
  })

  await settingsFile.loadPreferences()
  await settingsFile.loadEvalSettings("shop.api")

  expect(server.puts.map(({ body }) => body)).toEqual([
    {
      settings: { mode: "light" },
      sidebarCollapsed: true,
      agentsView: "grid",
      pageSizes: { configs: 25 },
    },
    {
      cardViews: { "pass-rate": { range: "7d" } },
      overviewView: "table",
      evalLayout: { run: { x: 1, y: 2 } },
    },
  ])
})

it("takes the file over the browser, and saves nothing for it", async () => {
  const server = fakeServer({
    [PREFERENCES]: { agentsView: "list", pageSizes: { agentsList: 50 } },
  })
  const { settingsFile, texts } = browser(server, {
    "sift.agents.view": "grid",
  })

  await settingsFile.loadPreferences()

  expect(Object.fromEntries(texts)).toEqual({
    "sift.agents.view": "list",
    "sift.agents.pageSize": "50",
  })
  expect(server.puts).toEqual([])
})

it("saves a change against the tag of the save before it", async () => {
  const server = fakeServer({ [PREFERENCES]: { later: "kept" } })
  const { settingsFile, write } = browser(server)
  await settingsFile.loadPreferences()

  write("sift.agents.view", "grid")
  await quiet()
  write("sift.agents.view", "list")
  await quiet()

  expect(server.puts.map(({ ifMatch }) => ifMatch)).toEqual(['"1"', '"2"'])
  expect(server.body(PREFERENCES)).toEqual({
    later: "kept",
    agentsView: "list",
  })
  expect(settingsFile.state("preferences")).toEqual({ kind: "saved" })
})

it("merges its change into what another browser saved meanwhile", async () => {
  const server = fakeServer({
    [PREFERENCES]: { agentsView: "list", sidebarCollapsed: false },
  })
  const { settingsFile, texts, write } = browser(server)
  await settingsFile.loadPreferences()
  server.save(PREFERENCES, { agentsView: "list", sidebarCollapsed: true })

  write("sift.agents.view", "grid")
  await quiet()

  expect(server.body(PREFERENCES)).toEqual({
    agentsView: "grid",
    sidebarCollapsed: true,
  })
  expect(texts.get("sift.sidebarCollapsed")).toBe("true")
})

it("writes nothing over a file it could not read, until a read works", async () => {
  const server = fakeServer({ [PREFERENCES]: { sidebarCollapsed: true } })
  const broken = { error: "not an object", code: "settings_unreadable" }
  server.failure = Response.json(broken, { status: 500 })
  const { settingsFile, write } = browser(server, {
    "sift.agents.view": "grid",
  })

  await settingsFile.loadPreferences()
  write("sift.agents.view", "list")
  await quiet()

  expect(server.puts).toEqual([])
  expect(settingsFile.state("preferences")).toEqual({
    kind: "local",
    reason: "the settings file could not be read: not an object",
  })

  server.failure = null
  write("sift.agents.view", "grid")
  await quiet()

  expect(server.body(PREFERENCES)).toEqual({
    sidebarCollapsed: true,
    agentsView: "grid",
  })
})

it("saves a waiting change to the eval it was made on after a switch", async () => {
  const server = fakeServer()
  const { settingsFile, write } = browser(server)
  await settingsFile.loadEvalSettings("shop.api")

  write("sift.overviewView.shop.api", "table")
  await settingsFile.loadEvalSettings("other")
  await quiet()

  expect(server.body(SETTINGS)).toEqual({ overviewView: "table" })
  expect(server.body("/api/evals/other/settings")).toEqual({})
})

it("keeps a change made while the file was on its way", async () => {
  const server = fakeServer({ [PREFERENCES]: { agentsView: "list" } })
  let answer = () => {}
  server.hold = new Promise((resolve) => (answer = resolve))
  const { settingsFile, texts, write } = browser(server)

  const loading = settingsFile.loadPreferences()
  write("sift.agents.view", "grid")
  answer()
  await loading
  await quiet()

  expect(texts.get("sift.agents.view")).toBe("grid")
  expect(server.body(PREFERENCES)).toEqual({ agentsView: "grid" })
  expect(server.body(SETTINGS)).toEqual({})
})
