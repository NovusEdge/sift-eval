import type { CheckResult, GradeRecord, TrialDetail } from "@/lib/api"

type Grade = "checked" | "judged" | "unobserved"

/** `graded_verdict` as sift_eval/verdict.py builds it; the API types it as an open object. */
type GradedVerdict = {
  verdict: "pass" | "fail" | "unknown"
  grade: Grade | null
  outcomes: Outcome[]
}

export type Outcome = {
  name: string
  kind: "wanted" | "forbidden" | "watched"
  answer: "top" | "bot" | "unknown"
  grade: Grade | null
  /** Absent from a grade that an earlier sift saved, where an outcome is named after its check. */
  checks?: string[]
}

const gradedOf = (grade: GradeRecord | null) =>
  (grade?.graded_verdict ?? null) as GradedVerdict | null

export function outcomeOf(
  grade: GradeRecord | null,
  check: CheckResult
): Outcome | undefined {
  return gradedOf(grade)?.outcomes.find((outcome) =>
    outcome.checks
      ? outcome.checks.includes(check.name)
      : outcome.name === check.name
  )
}

/**
 * Whether this check's own answer is checked. An outcome with several checks is checked as soon
 * as one of them is, so the check's assumptions have to say which (verdict.py, `_check_vote`).
 */
export function isChecked(check: CheckResult, outcome: Outcome | undefined) {
  return (
    outcome?.grade === "checked" &&
    (check.verdict === "pass" || check.verdict === "fail") &&
    check.assumptions !== undefined &&
    check.assumptions.every(({ holds }) => holds === true)
  )
}

export type Proof = { word: string; gloss: string; title: string }

const PROOF: Record<Grade, Proof> = {
  checked: {
    word: "checked",
    gloss: "from record",
    title: "Read from the run record by a rule tested on this trial",
  },
  judged: {
    word: "judged",
    gloss: "by check",
    title: "The check's own answer",
  },
  unobserved: {
    word: "unobserved",
    gloss: "accepted",
    title: "Accepted without looking",
  },
}

/** How well founded the verdict is. Null for a trial with no graded verdict. */
export function proofOfVerdict({
  grade,
}: Pick<TrialDetail, "grade">): Proof | null {
  const graded = gradedOf(grade)
  if (!graded) return null
  if (graded.verdict === "unknown" || !graded.grade) {
    return {
      word: "cannot tell",
      gloss: "from record",
      title: "The record does not settle it",
    }
  }
  const proof = PROOF[graded.grade]
  if (graded.verdict === grade?.verdict) return proof
  // The grade is of the graded verdict, so it must not read as backing a different word above it.
  return { ...proof, word: `record ${graded.verdict}`, gloss: proof.word }
}

export function proofTitle(grade: string): string | undefined {
  return PROOF[grade as Grade]?.title
}

function answerWord({ kind, answer }: Outcome): string {
  if (answer === "unknown") return "?"
  if (kind === "forbidden") {
    return answer === "top" ? "happened" : "did not happen"
  }
  return answer === "top" ? "holds" : "broken"
}

/** What a check's row opens on, as name and value. Empty when there is nothing to open. */
export function checkFacts(
  grade: GradeRecord | null,
  check: CheckResult
): [string, string][] {
  const outcome = outcomeOf(grade, check)
  const metrics = Object.entries(check.metrics).map(
    ([name, value]): [string, string] => [
      name.replaceAll("_", " "),
      typeof value === "object" ? JSON.stringify(value) : String(value),
    ]
  )
  if (!outcome && check.score === null && metrics.length === 0) return []
  const ofOutcome: [string, string][] = outcome
    ? [
        ["outcome", outcome.name],
        ["kind", outcome.kind],
        ["answer", answerWord(outcome)],
        ["proof", proofOfCheck(check, outcome)],
      ]
    : []
  return [
    ...ofOutcome,
    ["score", check.score === null ? "?" : check.score.toFixed(2)],
    ...metrics,
  ]
}

function proofOfCheck(check: CheckResult, outcome: Outcome): string {
  if (isChecked(check, outcome)) return "checked"
  if (outcome.grade === "checked") return "judged"
  return outcome.grade ?? "?"
}
