import {
  useEffect,
  useEffectEvent,
  useState,
  useSyncExternalStore,
} from "react"

export type ApiState<T> = {
  data: T | null
  /** An `ApiError` when the server or a proxy answered, a plain `Error` when nothing did. */
  error: Error | null
  loading: boolean
}

type Answer<T> = { key: string; data: T | null; error: Error | null }

/** The data already held for the same key outlives a failure; data for another key does not. */
export function answerAfterFailure<T>(
  previous: Answer<T> | null,
  key: string,
  error: Error
): Answer<T> {
  return { key, data: previous?.key === key ? previous.data : null, error }
}

/**
 * Runs the fetcher on mount and whenever `deps` change. They are compared as JSON, so an
 * object built during render, such as the filters, is a fine dependency.
 *
 * `data` is always for the current deps: it goes back to null while the first answer for new
 * deps loads, and an answer that arrives for earlier deps is dropped.
 *
 * With `refetchOnFocus` it also asks again when the window regains focus. The previous data
 * stays, without `loading`, until new data replaces it. If the refetch fails, `data` and
 * `error` are both set: the data is the last that loaded. An `error` with null `data` means
 * nothing has loaded for these deps. A fetcher gives null when there is nothing to ask for yet.
 */
export function useApi<T>(
  fetcher: () => Promise<T | null>,
  deps: readonly unknown[],
  { refetchOnFocus = false }: { refetchOnFocus?: boolean } = {}
): ApiState<T> {
  const key = JSON.stringify(deps)
  const [answer, setAnswer] = useState<Answer<T> | null>(null)
  const [timesFocused, setTimesFocused] = useState(0)
  const fetchCurrent = useEffectEvent(fetcher)

  useEffect(() => {
    if (!refetchOnFocus) return
    const refetch = () => setTimesFocused((times) => times + 1)
    window.addEventListener("focus", refetch)
    return () => window.removeEventListener("focus", refetch)
  }, [refetchOnFocus])

  useEffect(() => {
    let isStale = false
    trackRequest(fetchCurrent()).then(
      (data) => {
        if (!isStale) setAnswer({ key, data, error: null })
      },
      (error: Error) => {
        if (isStale) return
        setAnswer((previous) => answerAfterFailure(previous, key, error))
      }
    )
    return () => {
      isStale = true
    }
  }, [key, timesFocused])

  if (answer?.key !== key) return { data: null, error: null, loading: true }
  return { data: answer.data, error: answer.error, loading: false }
}

/**
 * One state for a screen that needs several requests. `data` is a tuple in the order given,
 * null until every request has data. `data` and `error` together mean a failed refetch, as in
 * `useApi`. While `data` is null, `error` comes only from a request that has no data, so a
 * failed refetch of one does not show as an error while another is still loading.
 */
export function combineAnswers<T extends readonly unknown[]>(
  ...requests: { [K in keyof T]: ApiState<T[K]> }
): ApiState<T> {
  const states: readonly ApiState<unknown>[] = requests
  const hasAllData = states.every(({ data }) => data !== null)
  const failed = states.find(
    ({ data, error }) => error && (hasAllData || data === null)
  )
  return {
    data: hasAllData ? (states.map(({ data }) => data) as unknown as T) : null,
    error: failed?.error ?? null,
    loading: states.some(({ loading }) => loading),
  }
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
