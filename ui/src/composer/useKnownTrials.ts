import { useMemo } from "react"

import { useEvalData } from "@/shell/evalData"

import { type KnownTrials, trialKey } from "./picks"

/** The eval's trials as last read, to tell a picked trial that was deleted since. */
export function useKnownTrials(): KnownTrials {
  const { data } = useEvalData().trials
  return useMemo(() => data && new Set(data.map(trialKey)), [data])
}
