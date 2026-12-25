import type { ProposalEvidence } from "@/lib/api"

import { listed, verdictWord } from "./outcomes"

export type Answer = ProposalEvidence["answers"][number]

export const isSameTrial = (
  a: { task: string; config_slug: string; trial_id: string },
  b: { task: string; config_slug: string; trial_id: string }
) =>
  a.task === b.task &&
  a.config_slug === b.config_slug &&
  a.trial_id === b.trial_id

/** The checks that had no preview and have been tried since, with a count of their answers. */
export function triedChecks({ not_run, answers }: ProposalEvidence) {
  return Object.keys(not_run)
    .map((check) => ({
      check,
      verdicts: answers
        .filter((answer) => answer.check === check)
        .map((answer) => answer.verdict),
    }))
    .filter(({ verdicts }) => verdicts.length > 0)
    .map(({ check, verdicts }) => ({
      check,
      trials: verdicts.length,
      answers: listed(
        [...new Set(["pass", "fail", ...verdicts])]
          .map((verdict) => ({
            verdict,
            count: verdicts.filter((other) => other === verdict).length,
          }))
          .filter(({ count }) => count > 0)
          .map(({ verdict, count }) => `${count} ${verdictWord(verdict)}`)
      ),
    }))
}

/** For each check, its answers on the trials sift picked. */
export function pickSentences(evidence: ProposalEvidence) {
  const onPicks = evidence.answers.filter((answer) =>
    evidence.picks.some((pick) => isSameTrial(pick, answer))
  )
  const checks = [...new Set(onPicks.map((answer) => answer.check))]
  return checks.map((check) => {
    const picks = onPicks.filter((answer) => answer.check === check)
    const [{ verdict }] = picks
    const agree = picks.every(
      (answer) => answer.verdict === verdict && !answer.cut_off
    )
    return { check, picks, verdictForAll: agree ? verdict : null }
  })
}
