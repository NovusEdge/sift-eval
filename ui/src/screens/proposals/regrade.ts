import type {
  ProposalPreview,
  ProposalRevision,
  RegradeProgress,
  RegradeScope,
  VerdictChange,
} from "@/lib/api"

import { counted, signsTitle } from "./effect/outcomes"

const movedCount = (
  changes: readonly VerdictChange[],
  before: string,
  after: string
) =>
  changes.filter((change) => change.before === before && change.after === after)
    .length

const WAYS = [
  ["pass", "fail", "from pass to fail"],
  ["fail", "pass", "from fail to pass"],
] as const

/** What a regrade changed so far, and what the preview had said. */
export function regradeSummary(
  { trials, remaining, changes }: RegradeProgress,
  preview: ProposalPreview
): { lead: string; basis: string } {
  const soFar = remaining > 0 ? " so far" : ""
  const moved = WAYS.map(([before, after, way]) => ({
    count: movedCount(changes, before, after),
    way,
  }))
    .filter(({ count }) => count > 0)
    .map(({ count, way }) => `${counted(count, "trial")} went ${way}`)
  const lead = moved.length
    ? `${moved.join(", ")}${soFar}.`
    : `No trial changed between pass and fail${soFar}.`
  const expected = WAYS.map(([before, after, way]) => ({
    happened: movedCount(changes, before, after),
    foreseen: movedCount(preview.changes, before, after),
    way,
  }))
    .filter(({ happened, foreseen }) => happened > 0 || foreseen > 0)
    .map(({ foreseen, way }) => `${foreseen} ${way}`)
  const basis = [
    remaining === 0 && `All ${trials} trials are graded again.`,
    !preview.not_possible &&
      preview.compared > 0 &&
      `The preview expected ${expected.join(" and ") || "no change between them"}.`,
  ]
    .filter(Boolean)
    .join(" ")
  return { lead, basis }
}

export const gradedAgain = (trials: number | null) =>
  trials ?? "not known: a saved grade cannot be read"

/** What to say of an accepted change that has no regrade progress to show. */
export function regradeStanding(scope: RegradeScope | null): {
  title: string
  text?: string
  offersCommand: boolean
} {
  if (!scope) {
    return {
      title: "The grader or a file it uses has changed again since",
      text: "What this change alone did to your results can no longer be told.",
      offersCommand: false,
    }
  }
  if (scope.trials === null) {
    return {
      title: "A saved grade cannot be read",
      text: "sift cannot tell which saved trials still have their old grades.",
      offersCommand: false,
    }
  }
  if (scope.trials === 0) {
    return { title: "The saved trials are graded again", offersCommand: false }
  }
  return {
    title: "The saved trials still have their old grades",
    offersCommand: true,
  }
}

/** What in a revision points to a wrong check, short enough for the dialog. */
export function wrongSigns(
  revision: ProposalRevision
): { title: string; text: string } | null {
  const { look_at: signs, examples, evidence } = revision
  if (signs.length === 0) return null
  const named = examples.filter((example) => !example.dropped)
  const wrong = named.filter((example) => example.outcome === "wrong").length
  const allFail = new Set(
    evidence.per_task
      .filter((t) => t.passing > 0 && t.passing_failed === t.passing)
      .map((t) => t.task)
  ).size
  const facts = [
    wrong > 0 &&
      `answers ${wrong} of the agent's ${counted(named.length, "example")} wrong`,
    allFail > 0 && `fails every passing trial of ${counted(allFail, "task")}`,
  ].filter(Boolean)
  return {
    title: signsTitle(signs.length),
    text: facts.length ? `It ${facts.join(", and ")}.` : signs[0],
  }
}

/** Why the effect is not known before a try: which checks have no answers, and what they do. */
export function notKnownText(
  { evidence }: ProposalRevision,
  scope: RegradeScope
): string {
  const notRun = Object.keys(evidence.not_run)
  const checks = notRun.length ? notRun : evidence.new_checks
  const asks = scope.judge_checks.some((judge) => checks.includes(judge.check))
  const runs = scope.commands.some((command) => checks.includes(command.check))
  const does = [runs && "runs a command", asks && "calls a model"]
    .filter(Boolean)
    .join(" or ")
  const things = [runs && "command", asks && "model"].filter(Boolean)
  const subject =
    checks.length === 1
      ? `The check ${checks[0]} ${does || "was not run"}`
      : `The checks ${checks.join(" and ")} were not run`
  return `${subject}, and sift runs no ${things.join(" or ") || "command"} from a proposal before you allow it.`
}

/** "12: the agent's 2 examples, and 10 that sift picked", or the number alone. */
export function trialsTried(
  trials: number,
  { examples, evidence, hidden_tests, new_task }: ProposalRevision
): string {
  if (new_task) {
    return `${trials}: one where nothing was done, and one with the reference patch`
  }
  const named = examples.filter((example) => !example.dropped).length
  const picked = evidence.picks.length
  const nothingDone = hidden_tests ? 1 : 0
  const parts = [
    nothingDone && "one where nothing was done",
    named && `the agent's ${counted(named, "example")}`,
    picked && `${picked} that sift picked`,
  ].filter(Boolean)
  // The rest are known runs, which have a section of their own.
  if (parts.length < 2 || nothingDone + named + picked !== trials) {
    return String(trials)
  }
  return `${trials}: ${parts.slice(0, -1).join(", ")}, and ${parts.at(-1)}`
}

export function addedLines(files: ProposalRevision["files"]): string {
  const lines = files.flatMap((file) =>
    file.diff.split("\n").filter((line) => !/^(\+\+\+|---) /.test(line))
  )
  const paths = files.map((file) => file.path).join(" and ")
  const added = lines.filter((line) => line.startsWith("+")).length
  if (added === 0 || lines.some((line) => line.startsWith("-"))) {
    return `${paths} changes now.`
  }
  return added === 1
    ? `1 line is added to ${paths} now.`
    : `The ${added} lines are added to ${paths} now.`
}
