import type { ProposalPreview, VerdictChange } from "@/lib/api"

// A graded verdict can also be "unknown", and another program's grade file can use any name.
const VERDICT_WORDS: Partial<Record<string, string>> = {
  error: "grading error",
  ungraded: "not graded",
  uncertain: "undecided",
}

export const verdictWord = (verdict: string) =>
  VERDICT_WORDS[verdict] ?? verdict

/** "pass to fail" */
export const changeWords = ({
  before,
  after,
}: Pick<VerdictChange, "before" | "after">) =>
  `${verdictWord(before)} to ${verdictWord(after)}`

export const signsTitle = (signs: number) =>
  `${counted(signs, "sign")} that this check is wrong`

export const counted = (count: number, noun: string) =>
  `${count} ${noun}${count === 1 ? "" : "s"}`

/** "a, b and c" */
export function listed(items: string[]): string {
  if (items.length < 2) return items.join("")
  return `${items.slice(0, -1).join(", ")} and ${items.at(-1)}`
}

const isPassToFail = (before: string, after: string) =>
  before === "pass" && after === "fail"

const MOVES = {
  go: ["goes from", "go from"],
  went: ["went from", "went from"],
  graded: [
    "changes its graded verdict from",
    "change their graded verdict from",
  ],
}

/** One sentence for each pair of verdicts that trials move between, pass to fail first. */
export function changeSentences(
  changes: readonly VerdictChange[],
  tense: keyof typeof MOVES = "go"
): string[] {
  const pairs = new Map<
    string,
    { before: string; after: string; count: number }
  >()
  for (const { before, after } of changes) {
    const key = JSON.stringify([before, after])
    const pair = pairs.get(key) ?? { before, after, count: 0 }
    pair.count += 1
    pairs.set(key, pair)
  }
  return [...pairs.values()]
    .sort(
      (a, b) =>
        Number(isPassToFail(b.before, b.after)) -
          Number(isPassToFail(a.before, a.after)) || b.count - a.count
    )
    .map(({ before, after, count }) => {
      const move = MOVES[tense][count === 1 ? 0 : 1]
      return `${counted(count, "trial")} ${move} ${changeWords({ before, after })}.`
    })
}

/** How many of the saved trials the preview answered for, and why not for the others. */
export function comparedSentence(preview: ProposalPreview): string {
  const { compared, stale, needs_skipped_check, not_reached } = preview
  const leftOut = [
    {
      count: stale,
      one: "has an older grade",
      many: "have older grades",
    },
    {
      count: needs_skipped_check,
      one: "needs a judge that was skipped when it was graded",
      many: "need a judge that was skipped when they were graded",
    },
    {
      count: not_reached,
      one: "was not reached in time",
      many: "were not reached in time",
    },
  ].filter((reason) => reason.count > 0)
  const others = stale + needs_skipped_check + not_reached
  const total = compared + others
  const first = `${compared} of ${counted(total, "saved trial")} compared.`
  if (leftOut.length === 0) return first
  if (leftOut.length === 1) {
    const [{ count, one, many }] = leftOut
    const rest =
      count === 1 ? `The other one ${one}.` : `The other ${count} ${many}.`
    return `${first} ${rest}`
  }
  const reasons = leftOut.map(
    ({ count, one, many }) => `${count} ${count === 1 ? one : many}`
  )
  return `${first} Of the other ${others}, ${listed(reasons)}.`
}

const changeKey = (change: VerdictChange) =>
  JSON.stringify([
    change.task,
    change.config_slug,
    change.trial_id,
    change.before,
    change.after,
  ])

/** The graded changes that say something the verdict changes do not. */
export function differingGraded(preview: ProposalPreview): VerdictChange[] {
  const verdicts = new Set(preview.changes.map(changeKey))
  return preview.graded_changes.filter(
    (change) => !verdicts.has(changeKey(change))
  )
}
