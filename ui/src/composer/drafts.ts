import { useSyncExternalStore } from "react"

import type { Chosen } from "./picks"

/** What the person is writing, and what they picked for it. */
export type Draft = { text: string; picks: readonly Chosen[] }

export const NO_DRAFT: Draft = { text: "", picks: [] }

// Kept outside the screens, which unmount when the person opens another one.
const drafts = new Map<string, Draft>()
const listeners = new Set<() => void>()

function subscribe(listener: () => void) {
  listeners.add(listener)
  return () => void listeners.delete(listener)
}

function write(key: string, draft: Draft) {
  if (draft.text || draft.picks.length > 0) drafts.set(key, draft)
  else drafts.delete(key)
  listeners.forEach((listener) => listener())
}

const read = (key: string) => drafts.get(key) ?? NO_DRAFT

/** Empties the bar unless it was changed after `sent` went. */
export function clearSent(key: string, sent: Draft) {
  const { text, picks } = read(key)
  if (text === sent.text && picks === sent.picks) write(key, NO_DRAFT)
}

export function useDraft(key: string) {
  const draft = useSyncExternalStore(subscribe, () => read(key))
  return [
    draft,
    (change: Partial<Draft>) => write(key, { ...read(key), ...change }),
  ] as const
}
