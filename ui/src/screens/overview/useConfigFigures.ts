import { useMemo } from "react"

import type { Summary, TrialListItem } from "@/lib/api"
import { useFilters } from "@/lib/filters"
import { useSettings } from "@/lib/settings"
import { useRunningIds } from "@/shell/runs"

import { figuresByConfig, seriesStyles } from "./figures"

/** The configs among the filtered trials: their figures, and their styles in the charts. */
export function useConfigFigures({
  summary,
  evalTrials,
  trials,
}: {
  summary: Summary
  /** Every trial of the eval, whatever the filters. */
  evalTrials: TrialListItem[]
  trials: TrialListItem[]
}) {
  const { task } = useFilters().filters
  const { regressionThreshold } = useSettings().settings
  /** A share: 5 points is 0.05. */
  const threshold = regressionThreshold / 100
  const running = useRunningIds()

  const figures = useMemo(() => {
    // The previous batch has to follow the task filter to be comparable.
    const baseline = task
      ? evalTrials.filter((trial) => trial.task === task)
      : evalTrials
    return figuresByConfig(trials, baseline, summary, threshold, running)
  }, [trials, evalTrials, summary, task, threshold, running])

  const series = useMemo(() => {
    const shownConfigs = new Set(trials.map((trial) => trial.config_slug))
    return seriesStyles(evalTrials, shownConfigs)
  }, [trials, evalTrials])

  return { figures, series, threshold }
}
