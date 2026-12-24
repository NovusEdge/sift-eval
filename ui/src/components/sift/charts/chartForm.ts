import { ChartColumn, ChartLine, Rows3 } from "lucide-react"

import type { SeriesPoint } from "@/lib/data/series"

import { opensOnTrials } from "./trialForms"

/** The ways to draw a pass rate. */
export const CHART_FORMS = [
  {
    id: "lines",
    label: "Lines: pass rate by batch",
    icon: ChartLine,
    block: "passrate.form.lines",
  },
  {
    id: "failures",
    label: "Failures: share not passed by batch",
    icon: ChartColumn,
    block: "passrate.form.failures",
  },
  {
    id: "trials",
    label: "Trials: one mark per trial",
    icon: Rows3,
    block: "passrate.form.trials",
  },
] as const
export type ChartForm = (typeof CHART_FORMS)[number]["id"]

export const TRIALS_HINT =
  "one mark per trial, oldest first; a wider space starts a new batch"

/** The form to draw where nobody has chosen one. `configs` are those the chart names. */
export function openingForm(
  points: readonly SeriesPoint[],
  configs: readonly string[]
): ChartForm {
  return opensOnTrials(points, configs) ? "trials" : "lines"
}

/** The stored choice if it is a form, else the opening rule's. */
export function chosenForm(
  stored: string | null,
  points: readonly SeriesPoint[],
  configs: readonly string[]
): ChartForm {
  const chosen = CHART_FORMS.find(({ id }) => id === stored)
  return chosen?.id ?? openingForm(points, configs)
}
