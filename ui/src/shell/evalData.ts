import { createContext, useContext } from "react"

import type { Summary, TrialListItem } from "@/lib/api"
import type { ApiState } from "@/lib/useApi"

export type EvalData = {
  summary: ApiState<Summary>
  trials: ApiState<TrialListItem[]>
}

export const EvalDataContext = createContext<EvalData | null>(null)

/** The whole eval with no filter applied. App fetches it on load and on window focus. */
export function useEvalData(): EvalData {
  const data = useContext(EvalDataContext)
  if (!data) throw new Error("useEvalData needs EvalDataContext above it")
  return data
}
