import {
  createContext,
  useContext,
  useEffect,
  useEffectEvent,
  useMemo,
  useRef,
  useState,
} from "react"

import { type BatchProgress, fetchBatchProgress } from "@/lib/api"
import { runningIds } from "@/lib/data/runProgress"
import { useLiveApi } from "@/lib/live"

/** A run that was killed stops reporting, and nothing then says that it has stopped. */
const LOOK_WHILE_RUNNING_MS = 15_000
const FINISHED_SHOWN_FOR_MS = 8_000
const NONE: BatchProgress[] = []

/** The progress of an eval's batches, kept up to date. Empty for a null name. */
export function useBatchProgress(evalName: string | null): BatchProgress[] {
  const { data, refetch } = useLiveApi(
    async () => (evalName === null ? null : fetchBatchProgress(evalName)),
    [evalName],
    "batches"
  )
  const batches = data ?? NONE
  const isRunning = batches.some(({ state }) => state === "running")
  const lookAgain = useEffectEvent(() => refetch())
  useEffect(() => {
    if (!isRunning) return
    const timer = setInterval(() => lookAgain(), LOOK_WHILE_RUNNING_MS)
    return () => clearInterval(timer)
  }, [isRunning])
  return batches
}

export type Runs = {
  batches: BatchProgress[]
  /** Batches this page saw running, for a few seconds after they finished. */
  justFinished: ReadonlySet<string>
}

export const RunsContext = createContext<Runs>({
  batches: NONE,
  justFinished: new Set(),
})

export const useRuns = () => useContext(RunsContext)

export function useRunningIds(): ReadonlySet<string> {
  const { batches } = useRuns()
  return useMemo(() => runningIds(batches), [batches])
}

/** Held above the screens, so that going to another one does not restart a bar's time. */
export function useRunsData(evalName: string): Runs {
  const batches = useBatchProgress(evalName)
  const [seenRunning, setSeenRunning] = useState<ReadonlySet<string>>(new Set())
  const [expired, setExpired] = useState<ReadonlySet<string>>(new Set())
  const timed = useRef(new Set<string>())

  const unseen = batches.filter(
    ({ state, batch_id }) => state === "running" && !seenRunning.has(batch_id)
  )
  if (unseen.length > 0) {
    setSeenRunning(
      new Set([...seenRunning, ...unseen.map(({ batch_id }) => batch_id)])
    )
  }
  const justFinished = new Set(
    batches
      .filter(
        ({ state, batch_id }) =>
          state === "finished" &&
          seenRunning.has(batch_id) &&
          !expired.has(batch_id)
      )
      .map(({ batch_id }) => batch_id)
  )

  useEffect(() => {
    for (const id of justFinished) {
      if (timed.current.has(id)) continue
      timed.current.add(id)
      setTimeout(
        () => setExpired((ids) => new Set([...ids, id])),
        FINISHED_SHOWN_FOR_MS
      )
    }
  })

  return { batches, justFinished }
}
