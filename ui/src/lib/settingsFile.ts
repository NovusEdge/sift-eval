import { useEffect, useSyncExternalStore } from "react"

import { ApiError, errorFrom, usesFixtures } from "./api"
import { CARD_IDS } from "./cardViews"
import { announceStoredText, writeListeners } from "./settings"

/** `preferences` is the person's file, `settings` the one that sits beside the eval. */
export type DocumentName = "preferences" | "settings"

export type FileState =
  { kind: "saved" } | { kind: "saving" } | { kind: "local"; reason: string }

/** Where the text under one storage key goes in a document. */
type Place = {
  key: string
  path: string[]
  /** The text is a bare word. Every other one is JSON, and goes into the file parsed. */
  isText?: true
}

const PREFERENCES: Place[] = [
  { key: "sift.settings", path: ["settings"] },
  { key: "sift.sidebarCollapsed", path: ["sidebarCollapsed"] },
  { key: "sift.agents.view", path: ["agentsView"], isText: true },
  { key: "sift.agents.pageSize", path: ["pageSizes", "agentsList"] },
  { key: "sift.agents.gridPageSize", path: ["pageSizes", "agentsGrid"] },
  { key: "sift.blindSpots.pageSize", path: ["pageSizes", "blindSpots"] },
  { key: "sift.configs.pageSize", path: ["pageSizes", "configs"] },
  { key: "sift.experiments.pageSize", path: ["pageSizes", "experiments"] },
]

// The file is the eval's own, so the eval's name is in the storage keys and not in the paths.
const evalPlaces = (evalName: string): Place[] => [
  { key: `sift.dashboards.${evalName}`, path: ["dashboards"] },
  ...CARD_IDS.map((cardId) => ({
    key: `sift.cardView.${cardId}.${evalName}`,
    path: ["cardViews", cardId],
  })),
  { key: `sift.overviewLayout.${evalName}`, path: ["overviewLayout"] },
  {
    key: `sift.overviewView.${evalName}`,
    path: ["overviewView"],
    isText: true,
  },
  { key: `sift.eval.layout.${evalName}`, path: ["evalLayout"] },
]

/** A change waits this long for the next one, so a drag or a typed number is one save. */
const QUIET_MS = 400
const MAX_ROUNDS = 3

type Body = Record<string, unknown>

type File = {
  url: string
  places: Place[]
  state: FileState
  /** False until a read works. Nothing is written over a file that was not read. */
  isRead: boolean
  body: Body
  etag: string
  /** The texts written here since the last read or save, by storage key. */
  changed: Map<string, string>
  timer?: ReturnType<typeof setTimeout>
  /** One request at a time: a save needs the tag of the one before it. */
  work: Promise<void>
}

type Options = {
  fetch: typeof fetch
  getStorage: () => Pick<Storage, "getItem" | "setItem">
  /** Makes the screen read the storage again. */
  announce: () => void
}

export function createSettingsFile({ fetch, getStorage, announce }: Options) {
  const files: Partial<Record<DocumentName, File>> = {}
  const listeners = new Set<() => void>()

  function setState(file: File, state: FileState) {
    file.state = state
    listeners.forEach((listener) => listener())
  }

  function storedText(key: string): string | null {
    try {
      return getStorage().getItem(key)
    } catch {
      return null
    }
  }

  async function request(url: string, init?: RequestInit) {
    const response = await fetch(url, init)
    if (!response.ok) throw await errorFrom(response)
    return response
  }

  /** The file wins over the storage, except for what was changed here meanwhile. */
  async function read(file: File) {
    file.isRead = false
    const response = await request(file.url)
    const body: unknown = await response.json()
    if (!isObject(body)) throw new Error("it is not a JSON object")
    file.body = body
    file.etag = response.headers.get("ETag") ?? ""
    file.isRead = true

    let isDifferent = false
    for (const { key, path, isText } of file.places) {
      const value = valueAt(body, path)
      if (value === undefined || file.changed.has(key)) continue
      const text = isText ? String(value) : JSON.stringify(value)
      if (storedText(key) === text) continue
      try {
        getStorage().setItem(key, text)
        isDifferent = true
      } catch {
        // Storage that is full or blocked keeps what it has.
      }
    }
    if (isDifferent) announce()
  }

  /** The document with what this browser changed, and with what the file does not have yet. */
  function nextBody(file: File): Body | null {
    let next: Body | null = null
    for (const { key, path, isText } of file.places) {
      const changedText = file.changed.get(key)
      const isInFile = valueAt(file.body, path) !== undefined
      if (changedText === undefined && isInFile) continue
      const text = changedText ?? storedText(key)
      if (text === null) continue
      const value = isText ? text : parsed(text)
      if (value === undefined) continue
      next ??= structuredClone(file.body)
      setAt(next, path, value)
    }
    return next
  }

  async function save(file: File, isLeaving: boolean) {
    for (let round = 1; ; round += 1) {
      const body = nextBody(file)
      if (!body) return
      const sent = new Map(file.changed)
      try {
        const response = await request(file.url, {
          method: "PUT",
          headers: {
            "Content-Type": "application/json",
            "If-Match": file.etag,
          },
          body: JSON.stringify(body),
          keepalive: isLeaving,
        })
        file.body = body
        file.etag = response.headers.get("ETag") ?? ""
        // A key written again while this was on its way still has to be saved.
        for (const [key, text] of sent) {
          if (file.changed.get(key) === text) file.changed.delete(key)
        }
        return
      } catch (error) {
        const isStale = error instanceof ApiError && error.status === 412
        if (!isStale || round === MAX_ROUNDS) throw error
        await read(file)
      }
    }
  }

  /** Reads the file first where no read has worked yet, then saves what it lacks. */
  function sync(file: File, isLeaving = false) {
    clearTimeout(file.timer)
    file.timer = undefined
    file.work = file.work.then(async () => {
      try {
        if (!file.isRead) await read(file)
        await save(file, isLeaving)
        setState(file, { kind: file.timer ? "saving" : "saved" })
      } catch (error) {
        setState(file, { kind: "local", reason: reasonOf(error) })
      }
    })
    return file.work
  }

  function open(name: DocumentName, url: string, places: Place[]) {
    const file: File = {
      url,
      places,
      state: { kind: "saving" },
      isRead: false,
      body: {},
      etag: "",
      changed: new Map(),
      work: Promise.resolve(),
    }
    files[name] = file
    return sync(file)
  }

  return {
    loadPreferences() {
      return (
        files.preferences?.work ??
        open("preferences", "/api/preferences", PREFERENCES)
      )
    },
    loadEvalSettings(evalName: string) {
      const places = evalPlaces(evalName)
      const loaded = files.settings
      if (loaded?.places[0].key === places[0].key) return loaded.work
      // A change still waiting goes to the eval it was made on, which the url names.
      if (loaded?.timer) sync(loaded)
      const url = `/api/evals/${encodeURIComponent(evalName)}/settings`
      return open("settings", url, places)
    },
    changed(key: string, text: string) {
      const file = Object.values(files).find(({ places }) =>
        places.some((place) => place.key === key)
      )
      if (!file) return
      file.changed.set(key, text)
      clearTimeout(file.timer)
      file.timer = setTimeout(() => sync(file), QUIET_MS)
      if (file.state.kind === "saved") setState(file, { kind: "saving" })
    },
    /** Saves now what is still waiting: the page is closing. */
    flush() {
      for (const file of Object.values(files)) {
        if (file.timer) sync(file, true)
      }
    },
    state: (name: DocumentName) => files[name]?.state,
    subscribe(listener: () => void) {
      listeners.add(listener)
      return () => {
        listeners.delete(listener)
      }
    },
  }
}

function reasonOf(error: unknown): string {
  // What `fetch` throws when nothing answers.
  if (error instanceof TypeError) return "the sift server is not answering"
  if (error instanceof ApiError) {
    if (error.status === 404) {
      return "this sift serve is older than the settings file"
    }
    if (error.status === 413) return "they are over the 64 KB the file takes"
    if (error.code !== "settings_unreadable") return error.message
  }
  const message = error instanceof Error ? error.message : String(error)
  return `the settings file could not be read: ${message}`
}

const isObject = (value: unknown): value is Body =>
  typeof value === "object" && value !== null && !Array.isArray(value)

function parsed(text: string): unknown {
  try {
    return JSON.parse(text)
  } catch {
    return undefined
  }
}

const valueAt = (body: Body, path: string[]) =>
  path.reduce<unknown>(
    (value, name) => (isObject(value) ? value[name] : undefined),
    body
  )

function setAt(body: Body, [name, ...rest]: string[], value: unknown) {
  if (rest.length === 0) {
    body[name] = value
    return
  }
  const inner = isObject(body[name]) ? body[name] : {}
  body[name] = inner
  setAt(inner, rest, value)
}

const settingsFile = createSettingsFile({
  fetch: (input, init) => fetch(input, init),
  getStorage: () => localStorage,
  announce: announceStoredText,
})

/** Keeps the browser's settings in step with the two files. `evalName` is the summary's `suite`. */
export function useSettingsFiles(evalName: string | undefined) {
  useEffect(() => {
    if (usesFixtures()) return
    writeListeners.add(settingsFile.changed)
    window.addEventListener("pagehide", settingsFile.flush)
    settingsFile.loadPreferences()
    return () => {
      writeListeners.delete(settingsFile.changed)
      window.removeEventListener("pagehide", settingsFile.flush)
    }
  }, [])

  useEffect(() => {
    if (usesFixtures() || evalName === undefined) return
    settingsFile.loadEvalSettings(evalName)
  }, [evalName])
}

/** Why something is kept in this browser only, or null while both files take it. */
export function useLocalOnlyReason(): string | null {
  return useSyncExternalStore(settingsFile.subscribe, () => {
    if (usesFixtures()) return "this page shows sample data"
    for (const name of ["preferences", "settings"] as const) {
      const state = settingsFile.state(name)
      if (state?.kind === "local") return state.reason
    }
    return null
  })
}
