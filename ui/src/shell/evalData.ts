import { createContext, useContext } from "react"

import type { EvalEntry, Summary, TrialListItem } from "@/lib/api"
import type { ApiState } from "@/lib/useApi"

export type EvalData = {
  summary: ApiState<Summary>
  trials: ApiState<TrialListItem[]>
  /** The eval's entry in the list of evals, once that has loaded. */
  entry?: EvalEntry
}

export const EvalDataContext = createContext<EvalData | null>(null)

/** The whole eval with no filter applied. App fetches it on load and on window focus. */
export function useEvalData(): EvalData {
  const data = useContext(EvalDataContext)
  if (!data) throw new Error("useEvalData needs EvalDataContext above it")
  return data
}
