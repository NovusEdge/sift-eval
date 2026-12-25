import { keptState } from "./kept"
import type { Chosen } from "./picks"

export type Draft = {
  /** What the person is writing. */
  text: string
  /** What they picked for it. */
  picks: readonly Chosen[]
  /** Kept with the draft, because one message can hold things from several screens. */
  isPicking: boolean
}

export const NO_DRAFT: Draft = { text: "", picks: [], isPicking: false }

const drafts = keptState(NO_DRAFT)

export const isBlank = ({ text, picks }: Draft) =>
  text === "" && picks.length === 0

/** Empties the bar unless it was changed after `sent` went. */
export function clearSent(key: string, sent: Draft) {
  const { text, picks } = drafts.read(key)
  if (text === sent.text && picks === sent.picks) drafts.change(key, NO_DRAFT)
}

export function useDraft(key: string) {
  const draft = drafts.use(key)
  return [
    draft,
    (change: Partial<Draft>) => drafts.change(key, change),
  ] as const
}
