import { useSyncExternalStore } from "react"

// Kept outside the screen, which unmounts when the person opens a trial it links to.
const drafts = new Map<string, string>()
const listeners = new Set<() => void>()

function subscribe(listener: () => void) {
  listeners.add(listener)
  return () => void listeners.delete(listener)
}

function write(key: string, text: string) {
  if (text) drafts.set(key, text)
  else drafts.delete(key)
  listeners.forEach((listener) => listener())
}

const read = (key: string) => drafts.get(key) ?? ""

/** Empties the box unless words were typed after `sent` went. */
export function clearSent(key: string, sent: string) {
  if (read(key) === sent) write(key, "")
}

export function useDraft(key: string) {
  const text = useSyncExternalStore(subscribe, () => read(key))
  return [text, (typed: string) => write(key, typed)] as const
}
