import {
  useEffect,
  useEffectEvent,
  useRef,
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

/** `change` brings the held data up to date before the server is asked again. */
export function answerAfterChange<T>(
  previous: Answer<T> | null,
  change: (data: T) => T
): Answer<T> | null {
  if (!previous || previous.data === null) return previous
  return { ...previous, data: change(previous.data) }
}

const writeListeners = new Set<() => void>()

/**
 * Has every mounted request ask again, keeping what it holds. For a write that shows on many
 * screens, each with requests of its own.
 */
export function refetchEverything(): void {
  writeListeners.forEach((askAgain) => askAgain())
}

const staleListeners = new Set<() => void>()

/**
 * Has every mounted request with `refetchOnFocus` ask again: those are the ones whose answer
 * can change under the page.
 */
export function refetchWhatCanGoStale(): void {
  staleListeners.forEach((askAgain) => askAgain())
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
 *
 * `refetch` asks again the same way, for after a write. It first applies `change` to the data
 * held, and the answer to any request already under way is dropped, since it can predate the
 * write.
 */
export function useApi<T>(
  fetcher: () => Promise<T | null>,
  deps: readonly unknown[],
  { refetchOnFocus = false }: { refetchOnFocus?: boolean } = {}
): ApiState<T> & { refetch: (change?: (data: T) => T) => void } {
  const key = JSON.stringify(deps)
  const [answer, setAnswer] = useState<Answer<T> | null>(null)
  const [timesAskedAgain, setTimesAskedAgain] = useState(0)
  // A ref, not the effect's cleanup: `refetch` must drop the request before the next render.
  const latestRequest = useRef(0)
  // For changes the server reports, which must not drop a request under way: one that takes
  // longer than the gap between two reports would never be answered.
  const isAsking = useRef(false)
  const isBehind = useRef(false)
  const fetchCurrent = useEffectEvent(fetcher)

  useEffect(() => {
    if (!refetchOnFocus) return
    const askAgain = () => setTimesAskedAgain((times) => times + 1)
    const askOnceAnswered = () => {
      if (isAsking.current) isBehind.current = true
      else askAgain()
    }
    window.addEventListener("focus", askAgain)
    staleListeners.add(askOnceAnswered)
    return () => {
      window.removeEventListener("focus", askAgain)
      staleListeners.delete(askOnceAnswered)
    }
  }, [refetchOnFocus])

  useEffect(() => {
    const askAgain = () => setTimesAskedAgain((times) => times + 1)
    writeListeners.add(askAgain)
    return () => void writeListeners.delete(askAgain)
  }, [])

  useEffect(() => {
    const request = ++latestRequest.current
    isAsking.current = true
    isBehind.current = false
    const settle = () => {
      isAsking.current = false
      if (isBehind.current) setTimesAskedAgain((times) => times + 1)
    }
    trackRequest(fetchCurrent()).then(
      (data) => {
        if (request !== latestRequest.current) return
        setAnswer({ key, data, error: null })
        settle()
      },
      (error: Error) => {
        if (request !== latestRequest.current) return
        setAnswer((previous) => answerAfterFailure(previous, key, error))
        settle()
      }
    )
  }, [key, timesAskedAgain])

  const refetch = (change?: (data: T) => T) => {
    latestRequest.current += 1
    if (change) setAnswer((previous) => answerAfterChange(previous, change))
    setTimesAskedAgain((times) => times + 1)
  }

  if (answer?.key !== key) {
    return { data: null, error: null, loading: true, refetch }
  }
  return { data: answer.data, error: answer.error, loading: false, refetch }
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
