import type { TaskDefinition, TrialListItem } from "@/lib/api"

import type { ChainCheck } from "../checkResults"
import { stageTitle } from "./canvasEdits"
import { checkLine, configsLine, tasksLine, verdictLine } from "./stageLines"

/** What the dialog says about a stage of the eval. */
export type StageInfo = {
  kind: "task" | "config" | "run" | "check" | "verdict"
  title: string
  facts: string[]
  result?: { text: string; isAmber?: boolean } | null
  tasks?: TaskDefinition[]
  configs?: string[]
}

type EvalFacts = {
  tasks: TaskDefinition[]
  configs: string[]
  checks: ChainCheck[]
  trials: TrialListItem[] | null
  hasCounts: boolean
}

const counted = (count: number, noun: string) =>
  `${count} ${noun}${count === 1 ? "" : "s"}`

const lineOf = (text: string | null) => (text ? { text } : null)

/** Null for a stage the eval no longer has. */
export function stageInfo(
  stageId: string,
  { tasks, configs, checks, trials, hasCounts }: EvalFacts
): StageInfo | null {
  const title = stageTitle(stageId)
  switch (stageId) {
    case "tasks":
      return {
        kind: "task",
        title,
        facts: [counted(tasks.length, "task")],
        result: lineOf(tasksLine(tasks, trials)),
        tasks,
      }
    case "configs":
      return {
        kind: "config",
        title,
        facts: [counted(configs.length, "config")],
        result: lineOf(configsLine(configs, trials)),
        configs,
      }
    case "run":
      return {
        kind: "run",
        title,
        facts: [
          "Each task on each config",
          ...(trials ? [counted(trials.length, "trial")] : []),
        ],
      }
    case "verdict":
      return {
        kind: "verdict",
        title,
        facts: ["A required check that fails settles it"],
        result: lineOf(verdictLine(trials)),
      }
  }
  const index = checks.findIndex(({ name }) => `check ${name}` === stageId)
  if (index < 0) return null
  const check = checks[index]
  return {
    kind: "check",
    title,
    facts: [
      `Type: ${check.type}`,
      `Required: ${check.required ? "yes" : "no"}`,
      `Run order: ${index + 1} of ${checks.length}`,
    ],
    result: checkLine(check, hasCounts),
  }
}
