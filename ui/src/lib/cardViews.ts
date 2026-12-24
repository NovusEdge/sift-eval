import { useMemo, useSyncExternalStore } from "react"

import { CHART_FORMS, type ChartForm } from "@/components/sift/charts/chartForm"
import {
  TIME_RANGES,
  type TimeRangeId,
} from "@/components/sift/charts/timeRange"

import { textStore } from "./settings"

export type CardId = "pass-rate" | "pass-rate-cost"

/** What a person kept of a card's chart. An absent field is that field's default. */
export type CardView = {
  form?: ChartForm
  configs?: string[]
  range?: TimeRangeId
}

/** The pass rate card's form had a key of its own, holding the form's id and nothing else. */
const OLD_FORM_KEY = "sift.passRateForm"

// Kept, because a store holds the text that the browser refused.
const stores = new Map<string, ReturnType<typeof textStore>>()

function storeAt(key: string) {
  const store = stores.get(key) ?? textStore(key, () => localStorage)
  stores.set(key, store)
  return store
}

/** Keyed by eval name: every eval that one `sift serve` offers shares a storage. */
const viewKey = (evalName: string, cardId: CardId) =>
  `sift.cardView.${cardId}.${evalName}`

function readText(evalName: string, cardId: CardId): string | null {
  const own = storeAt(viewKey(evalName, cardId)).read()
  if (own !== null || cardId !== "pass-rate") return own
  const form = storeAt(`${OLD_FORM_KEY}.${evalName}`).read()
  return form === null ? null : JSON.stringify({ form })
}

/** The storage can hold anything, so each field is taken only if it is usable. */
function parseView(text: string | null): CardView {
  let saved: { form?: unknown; configs?: unknown; range?: unknown }
  try {
    saved = JSON.parse(text ?? "null") ?? {}
  } catch {
    return {}
  }
  const view: CardView = {}
  const form = CHART_FORMS.find(({ id }) => id === saved.form)
  if (form) view.form = form.id
  const range = TIME_RANGES.find(({ id }) => id === saved.range)
  if (range) view.range = range.id
  const { configs } = saved
  if (
    Array.isArray(configs) &&
    configs.length > 0 &&
    configs.every((config) => typeof config === "string")
  ) {
    view.configs = configs
  }
  return view
}

export function readCardView(evalName: string, cardId: CardId): CardView {
  return parseView(readText(evalName, cardId))
}

export function writeCardView(
  evalName: string,
  cardId: CardId,
  view: CardView
) {
  // An empty view is written too: with no text here, the old form key would be read again.
  storeAt(viewKey(evalName, cardId)).write(JSON.stringify(view))
  // The browser sends this event to other tabs only.
  window.dispatchEvent(new StorageEvent("storage"))
}

export function subscribeCardViews(onChange: () => void) {
  window.addEventListener("storage", onChange)
  return () => window.removeEventListener("storage", onChange)
}

/** The kept view of one card of one eval, and how to replace it. */
export function useCardView(evalName: string | undefined, cardId: CardId) {
  const text = useSyncExternalStore(subscribeCardViews, () =>
    evalName === undefined ? null : readText(evalName, cardId)
  )
  const view = useMemo(() => parseView(text), [text])
  function save(next: CardView) {
    if (evalName !== undefined) writeCardView(evalName, cardId, next)
  }
  return [view, save] as const
}
