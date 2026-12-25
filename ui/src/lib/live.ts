import { useEffect, useEffectEvent } from "react"

import { type ChangeKind, usesFixtures } from "./api"
import { useApi } from "./useApi"

type Listener = { kind: ChangeKind; onChange: () => void }

const listeners = new Set<Listener>()
let stream: EventSource | null = null

/**
 * Opens the page's one stream, or closes it. A browser keeps at most six connections to a
 * server over HTTP/1.1, over all its tabs, so a hidden tab gives its own back. The first
 * event of a stream names every kind, which brings a tab that was hidden up to date.
 */
function openOrClose() {
  const isWanted = listeners.size > 0 && !document.hidden && !usesFixtures()
  if (!isWanted) {
    stream?.close()
    stream = null
  } else if (!stream) {
    stream = new EventSource("/api/events")
    stream.onmessage = ({ data }) => {
      const { changed } = JSON.parse(data) as { changed: ChangeKind[] }
      for (const { kind, onChange } of [...listeners]) {
        if (changed.includes(kind)) onChange()
      }
    }
  }
}

/** Calls `onChange` for each change of this kind until the function it returns is called. */
export function subscribeToChanges(
  kind: ChangeKind,
  onChange: () => void
): () => void {
  const listener = { kind, onChange }
  listeners.add(listener)
  openOrClose()
  document.addEventListener("visibilitychange", openOrClose)
  return () => {
    listeners.delete(listener)
    if (listeners.size === 0) {
      document.removeEventListener("visibilitychange", openOrClose)
    }
    openOrClose()
  }
}

/** Runs `onChange` when the server says that something of this kind changed. */
export function useOnChange(kind: ChangeKind, onChange: () => void) {
  const change = useEffectEvent(onChange)
  useEffect(() => subscribeToChanges(kind, () => change()), [kind])
}

/** `useApi` that also asks again when the server says that something of this kind changed. */
export function useLiveApi<T>(
  fetcher: () => Promise<T | null>,
  deps: readonly unknown[],
  kind: ChangeKind
) {
  const answer = useApi(fetcher, deps, { refetchOnFocus: true })
  useOnChange(kind, () => answer.refetch())
  return answer
}
