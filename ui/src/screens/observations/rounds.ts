import type { Round, RoundTrial } from "@/lib/api"

export type Flips = {
  toFail: RoundTrial[]
  toPass: RoundTrial[]
  /** A judge check is unasked on one side, so a verdict there is of the other checks. */
  isPartial: boolean
}

const trialKey = ({ task, config_slug, trial_id }: RoundTrial) =>
  JSON.stringify([task, config_slug, trial_id])

/** Null when no trial has a verdict in both rounds, so no count can be given. */
export function flips(round: Round, older: Round): Flips | null {
  const before = new Map(
    older.trials.map((trial) => [trialKey(trial), trial.verdict])
  )
  const compared = round.trials.filter(
    (trial) => trial.verdict && before.get(trialKey(trial))
  )
  if (compared.length === 0) return null
  const moved = (from: string, to: string) =>
    compared.filter(
      (trial) => trial.verdict === to && before.get(trialKey(trial)) === from
    )
  return {
    toFail: moved("pass", "fail"),
    toPass: moved("fail", "pass"),
    isPartial:
      round.judge_checks_not_run.length > 0 ||
      older.judge_checks_not_run.length > 0,
  }
}
