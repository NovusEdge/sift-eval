import { useMemo, useSyncExternalStore } from "react"

import { COST_FORMS, type CostForm } from "@/components/sift/charts/costForms"
import {
  PASS_RATE_FORMS,
  type PassRateForm,
} from "@/components/sift/charts/passRateForms"
import {
  TIME_RANGES,
  type TimeRangeId,
} from "@/components/sift/charts/timeRange"

import { textStore } from "./settings"

export type CardId = "pass-rate" | "pass-rate-cost"

/** What a person kept of a card's chart. An absent field is that field's default. */
export type CardView = {
  form?: PassRateForm | CostForm
  configs?: string[]
  range?: TimeRangeId
}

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

const readText = (evalName: string, cardId: CardId) =>
  storeAt(viewKey(evalName, cardId)).read()

/** The forms each card has; a stored form of another card is not taken. */
const CARD_FORMS = {
  "pass-rate": PASS_RATE_FORMS,
  "pass-rate-cost": COST_FORMS,
}

export const CARD_IDS = Object.keys(CARD_FORMS) as CardId[]

/** The storage can hold anything, so each field is taken only if it is usable. */
function parseView(text: string | null, cardId: CardId): CardView {
  let saved: { form?: unknown; configs?: unknown; range?: unknown }
  try {
    saved = JSON.parse(text ?? "null") ?? {}
  } catch {
    return {}
  }
  const view: CardView = {}
  const form = CARD_FORMS[cardId].find(({ id }) => id === saved.form)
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
  return parseView(readText(evalName, cardId), cardId)
}

export function writeCardView(
  evalName: string,
  cardId: CardId,
  view: CardView
) {
  writeText(viewKey(evalName, cardId), JSON.stringify(view))
}

function writeText(key: string, text: string) {
  storeAt(key).write(text)
  // The browser sends this event to other tabs only.
  window.dispatchEvent(new StorageEvent("storage"))
}

function useStoredText(key: string | undefined) {
  return useSyncExternalStore(subscribeCardViews, () =>
    key === undefined ? null : storeAt(key).read()
  )
}

/** Where a card stands on Overview's grid, in columns and rows. */
export type CardPlace = {
  id: string
  x: number
  y: number
  w: number
  h: number
}

/** The kept places, or the defaults unless every card has a usable one. */
export function parseLayout(
  text: string | null,
  defaults: readonly CardPlace[]
): readonly CardPlace[] {
  let saved: unknown
  try {
    saved = JSON.parse(text ?? "null")
  } catch {
    return defaults
  }
  if (!Array.isArray(saved)) return defaults
  const places = defaults.map(({ id }) => {
    const own = saved.find((place) => place?.id === id)
    const isUsable = ["x", "y", "w", "h"].every((side) =>
      Number.isInteger(own?.[side])
    )
    return isUsable ? { id, x: own.x, y: own.y, w: own.w, h: own.h } : null
  })
  return places.every((place) => place !== null) ? places : defaults
}

/** The kept arrangement of one eval's cards. Saving null goes back to the default. */
export function useCardLayout(
  evalName: string | undefined,
  defaults: readonly CardPlace[]
) {
  const key = evalName === undefined ? undefined : layoutKey(evalName)
  const text = useStoredText(key)
  const layout = useMemo(() => parseLayout(text, defaults), [text, defaults])
  function save(next: readonly CardPlace[] | null) {
    if (key !== undefined) writeText(key, JSON.stringify(next))
  }
  return [layout, save] as const
}

const layoutKey = (evalName: string) => `sift.overviewLayout.${evalName}`

export type OverviewView = "charts" | "table"

/** Whether one eval's Overview shows its cards or its table. */
export function useOverviewView(evalName: string | undefined) {
  const key =
    evalName === undefined ? undefined : `sift.overviewView.${evalName}`
  const view: OverviewView = useStoredText(key) === "table" ? "table" : "charts"
  function save(next: OverviewView) {
    if (key !== undefined) writeText(key, next)
  }
  return [view, save] as const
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
  const view = useMemo(() => parseView(text, cardId), [text, cardId])
  function save(next: CardView) {
    if (evalName !== undefined) writeCardView(evalName, cardId, next)
  }
  return [view, save] as const
}
