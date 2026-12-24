import {
  useEffect,
  useEffectEvent,
  useState,
  useSyncExternalStore,
} from "react"

export type ApiState<T> = {
  data: T | null
  /** An `ApiError` when the server answered, a `TypeError` when nothing did. */
  error: Error | null
  loading: boolean
}

type Answer<T> = { key: string; data: T | null; error: Error | null }

/**
 * Runs the fetcher on mount and whenever `deps` change. They are compared as JSON, so an
 * object built during render, such as the filters, is a fine dependency.
 *
 * `data` is always the answer for the current deps: it goes back to null while the next one
 * loads, and an answer that arrives for earlier deps is dropped.
 */
export function useApi<T>(
  fetcher: () => Promise<T>,
  deps: readonly unknown[]
): ApiState<T> {
  const key = JSON.stringify(deps)
  const [answer, setAnswer] = useState<Answer<T> | null>(null)
  const fetchCurrent = useEffectEvent(fetcher)

  useEffect(() => {
    let isStale = false
    trackRequest(fetchCurrent()).then(
      (data) => {
        if (!isStale) setAnswer({ key, data, error: null })
      },
      (error: Error) => {
        if (!isStale) setAnswer({ key, data: null, error })
      }
    )
    return () => {
      isStale = true
    }
  }, [key])

  if (answer?.key !== key) return { data: null, error: null, loading: true }
  return { data: answer.data, error: answer.error, loading: false }
}

let pendingRequests = 0
const pendingListeners = new Set<() => void>()

/** True while any `useApi` request in the app is waiting for its answer. */
export function useIsAnyRequestLoading(): boolean {
  return useSyncExternalStore(subscribeToPending, () => pendingRequests > 0)
}

function subscribeToPending(onChange: () => void) {
  pendingListeners.add(onChange)
  return () => pendingListeners.delete(onChange)
}

function trackRequest<T>(request: Promise<T>): Promise<T> {
  changePending(1)
  return request.finally(() => changePending(-1))
}

function changePending(by: number) {
  pendingRequests += by
  pendingListeners.forEach((notify) => notify())
}
