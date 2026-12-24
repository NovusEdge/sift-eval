import { ChartColumn, ChartLine, Rows3 } from "lucide-react"

/** The ways to draw a pass rate. */
export const CHART_FORMS = [
  { id: "lines", label: "Lanes: pass rate by batch", icon: ChartLine },
  {
    id: "failures",
    label: "Failures: share not passed by batch",
    icon: ChartColumn,
  },
  { id: "trials", label: "Trials: one mark per trial", icon: Rows3 },
] as const
export type ChartForm = (typeof CHART_FORMS)[number]["id"]

export const TRIALS_HINT =
  "one mark per trial, oldest first; a wider space starts a new batch"
