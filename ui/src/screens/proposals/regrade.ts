import type {
  ProposalPreview,
  ProposalRevision,
  RegradeProgress,
  RegradeScope,
  VerdictChange,
} from "@/lib/api"

const counted = (count: number, noun: string) =>
  `${count} ${noun}${count === 1 ? "" : "s"}`

const movedCount = (
  changes: readonly VerdictChange[],
  before: string,
  after: string
) =>
  changes.filter((change) => change.before === before && change.after === after)
    .length

/** What a regrade changed so far, and what the preview had said. */
export function regradeSummary(
  { trials, remaining, changes }: RegradeProgress,
  preview: ProposalPreview
): { lead: string; basis: string } {
  const soFar = remaining > 0 ? " so far" : ""
  const moves = [
    [movedCount(changes, "pass", "fail"), "from pass to fail"],
    [movedCount(changes, "fail", "pass"), "from fail to pass"],
  ] as const
  const moved = moves
    .filter(([count]) => count > 0)
    .map(([count, way]) => `${counted(count, "trial")} went ${way}`)
  const lead = moved.length
    ? `${moved.join(", ")}${soFar}.`
    : `No trial changed between pass and fail${soFar}.`
  const basis = [
    remaining === 0 && `All ${trials} trials are graded again.`,
    !preview.not_possible &&
      preview.compared > 0 &&
      `The preview expected ${movedCount(preview.changes, "pass", "fail")}.`,
  ]
    .filter(Boolean)
    .join(" ")
  return { lead, basis }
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
    title:
      signs.length === 1
        ? "1 sign that this check is wrong"
        : `${signs.length} signs that this check is wrong`,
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
  { examples, evidence }: ProposalRevision
): string {
  const named = examples.filter((example) => !example.dropped).length
  const picked = evidence.picks.length
  if (named === 0 || picked === 0 || named + picked !== trials) {
    return String(trials)
  }
  return `${trials}: the agent's ${counted(named, "example")}, and ${picked} that sift picked`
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
