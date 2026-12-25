import { useMemo, useSyncExternalStore } from "react"

import type { ThemeMode, ThemeName } from "@/components/theme-provider"

import { type Currency, EUR, USD } from "./data/cost"

const STORAGE_KEY = "sift.settings"

export type Settings = {
  theme: ThemeName
  mode: ThemeMode
  /** In points: 5 is 5%. `trustMark` takes a share, so divide by 100 there. */
  regressionThreshold: number
  currency: Currency
  /** Whether a model's name is followed by the service it was run through. */
  showProvider: boolean
}

const DEFAULTS: Settings = {
  theme: "periwinkle",
  mode: "dark",
  regressionThreshold: 5,
  currency: USD,
  showProvider: false,
}

/** `isSaved` is false while the browser refuses to store the settings: a reload loses them. */
export function useSettings() {
  const saved = useSyncExternalStore(subscribe, store.read)
  const isSaved = useSyncExternalStore(subscribe, store.isStored)
  const settings = useMemo(() => parseSettings(saved), [saved])
  return { settings, isSaved, updateSettings }
}

/** Euros for one dollar. */
export function isEuroRate(rate: unknown): rate is number {
  return typeof rate === "number" && Number.isFinite(rate) && rate > 0
}

/** In points. A pass rate cannot move by more than 100 of them. */
export function isThreshold(points: unknown): points is number {
  return typeof points === "number" && points >= 0 && points <= 100
}

function updateSettings(changes: Partial<Settings>) {
  const next = { ...parseSettings(store.read()), ...changes }
  store.write(JSON.stringify(withDefaults(next)))
  announceStoredText()
}

/** The browser sends this event to other tabs only, and this one has to redraw too. */
export function announceStoredText() {
  window.dispatchEvent(new StorageEvent("storage"))
}

export function useStoredText(store: { read: () => string | null }) {
  return useSyncExternalStore(subscribe, store.read)
}

/** Told of each text a `textStore` writes. `settingsFile.ts` saves it to the file from here. */
export const writeListeners = new Set<(key: string, text: string) => void>()

const store = textStore(STORAGE_KEY, () => localStorage)

/**
 * The text under a key. One that the browser refuses to store is kept here instead, and read
 * until a later one is stored. `getStorage` can throw too: `localStorage` does where it is
 * blocked.
 */
export function textStore(
  key: string,
  getStorage: () => Pick<Storage, "getItem" | "setItem">
) {
  let refused: string | null = null
  return {
    read(): string | null {
      if (refused !== null) return refused
      try {
        return getStorage().getItem(key)
      } catch {
        return null
      }
    },
    write(text: string) {
      try {
        getStorage().setItem(key, text)
        refused = null
      } catch {
        refused = text
      }
      writeListeners.forEach((listener) => listener(key, text))
    },
    /** False after a refused write, until a later one is stored. */
    isStored: () => refused === null,
  }
}

function subscribe(onChange: () => void) {
  window.addEventListener("storage", onChange)
  return () => window.removeEventListener("storage", onChange)
}

export function parseSettings(stored: string | null): Settings {
  try {
    return withDefaults(JSON.parse(stored ?? "null"))
  } catch {
    return DEFAULTS
  }
}

/** The shape of `Settings` as far as anyone knows: the storage can hold anything. */
type SavedSettings = {
  theme?: unknown
  mode?: unknown
  regressionThreshold?: unknown
  currency?: { symbol?: unknown; rate?: unknown } | null
  showProvider?: unknown
} | null

/** Any value that is missing or unusable falls back to its default. */
function withDefaults(saved: SavedSettings): Settings {
  const { theme, mode, regressionThreshold: threshold, currency } = saved ?? {}
  const { symbol, rate } = currency ?? {}
  return {
    theme:
      theme === "periwinkle" || theme === "lavender" ? theme : DEFAULTS.theme,
    mode: mode === "light" ? "light" : DEFAULTS.mode,
    regressionThreshold: isThreshold(threshold)
      ? threshold
      : DEFAULTS.regressionThreshold,
    // Dollars or euros. Any other symbol is from when the symbol was typed by hand.
    currency:
      symbol === EUR.symbol
        ? { symbol: EUR.symbol, rate: isEuroRate(rate) ? rate : EUR.rate }
        : USD,
    showProvider: saved?.showProvider === true,
  }
}
