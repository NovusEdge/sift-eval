import { useMemo, useSyncExternalStore } from "react"

import type { ThemeName } from "@/components/theme-provider"

import type { Currency } from "./data/cost"

const STORAGE_KEY = "sift.settings"

export type Settings = {
  theme: ThemeName
  /** In points: 5 is 5%. `trustMark` takes a share, so divide by 100 there. */
  regressionThreshold: number
  currency: Currency
}

const DEFAULTS: Settings = {
  theme: "periwinkle",
  regressionThreshold: 5,
  currency: { symbol: "$", rate: 1 },
}

export function useSettings() {
  const stored = useSyncExternalStore(subscribe, readStored)
  const settings = useMemo(() => parseSettings(stored), [stored])
  return { settings, updateSettings }
}

function updateSettings(changes: Partial<Settings>) {
  const next = { ...parseSettings(readStored()), ...changes }
  localStorage.setItem(STORAGE_KEY, JSON.stringify(next))
  // The browser sends this event to other tabs only.
  window.dispatchEvent(new StorageEvent("storage", { key: STORAGE_KEY }))
}

function readStored(): string | null {
  return localStorage.getItem(STORAGE_KEY)
}

function subscribe(onChange: () => void) {
  window.addEventListener("storage", onChange)
  return () => window.removeEventListener("storage", onChange)
}

/** Any value that is missing or unusable falls back to its default. */
function parseSettings(stored: string | null): Settings {
  const saved = parseJson(stored)
  const { theme, regressionThreshold: threshold, currency } = saved ?? {}
  const { symbol, rate } = currency ?? {}
  return {
    theme:
      theme === "periwinkle" || theme === "lavender" ? theme : DEFAULTS.theme,
    regressionThreshold:
      Number.isFinite(threshold) && threshold >= 0
        ? threshold
        : DEFAULTS.regressionThreshold,
    currency: {
      symbol: typeof symbol === "string" ? symbol : DEFAULTS.currency.symbol,
      rate: Number.isFinite(rate) && rate > 0 ? rate : DEFAULTS.currency.rate,
    },
  }
}

function parseJson(text: string | null) {
  try {
    return JSON.parse(text ?? "null")
  } catch {
    return null
  }
}
