import type { CheckSpec, TrialDetail } from "../api"

export type EvalDefinition = {
  /** In run order; empty when the trial was not graded. */
  checks: Pick<CheckSpec, "name" | "type" | "required">[]
  task: { name: string; prompt: string; tags: string[] }
}

/** The grader's checks and the task as they were when this trial ran. */
export function evalDefinition({ run, grade }: TrialDetail): EvalDefinition {
  const checks = grade?.hash_inputs.grader?.checks ?? []
  return {
    checks: checks.map(({ name, type, required }) => ({
      name,
      type,
      required,
    })),
    task: {
      name: run.task,
      prompt: run.task_snapshot.prompt ?? "",
      tags: run.task_snapshot.tags ?? [],
    },
  }
}
