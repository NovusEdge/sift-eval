import type { Proposal, ProposalRevision } from "@/lib/api"

type NothingDone = NonNullable<Proposal["tryout"]>["nothing_done"]
type Reference = NonNullable<Proposal["tryout"]>["reference"]

/** What proposed hidden tests or a new task say of a run whose answer is plain, for one row of the page. */
export type TestRow = {
  label: string
  /** Null while no answer is known. */
  verdict: "pass" | "fail" | null
  tone: "good" | "bad" | "unknown"
  text: string
}

export function nothingDoneRow(nothingDone: NothingDone): TestRow {
  const row = { label: "A trial where nothing was done" }
  switch (nothingDone?.effect) {
    case "fails":
      return {
        ...row,
        verdict: "fail",
        tone: "good",
        text: "As it should: the tests notice that the work is missing.",
      }
    case "passes":
      return {
        ...row,
        verdict: "pass",
        tone: "bad",
        text: "The tests pass without any work, so they measure nothing and cannot be accepted.",
      }
    case "not_known":
      return {
        ...row,
        verdict: null,
        tone: "unknown",
        text: `Not known: ${nothingDone.says}.`,
      }
    default:
      return {
        ...row,
        verdict: null,
        tone: "unknown",
        text: "Not tried yet.",
      }
  }
}

/** Shown only without such a run: the known runs have their own section. */
export function noKnownGoodRow({
  hidden_tests: subject,
}: Pick<ProposalRevision, "hidden_tests">): TestRow | null {
  if (!subject || subject.has_known_good) return null
  return {
    label: "A solution known to be right",
    verdict: null,
    tone: "unknown",
    text: `Not checked: ${subject.task} has no confirmed known run that has to pass. Without one, a test that also fails right solutions can look like a good one.`,
  }
}

/** A new task's two answers: it has to fail without work and pass with the reference patch. */
export function newTaskRows(tryout: Proposal["tryout"]): TestRow[] {
  return [
    taskNothingDoneRow(tryout?.nothing_done ?? null),
    referenceRow(tryout?.reference ?? null),
  ]
}

function taskNothingDoneRow(nothingDone: NothingDone): TestRow {
  const row = nothingDoneRow(nothingDone)
  switch (nothingDone?.effect) {
    case "fails":
      return {
        ...row,
        text: "As it should: the task notices that the work is missing.",
      }
    case "passes":
      return {
        ...row,
        text: "The task passes without any work, so it measures nothing and cannot be accepted.",
      }
    case "not_known":
      return {
        ...row,
        text: `Not known, so it cannot be accepted: ${nothingDone.says}.`,
      }
    default:
      return row
  }
}

function referenceRow(reference: Reference): TestRow {
  const row = { label: "With the reference patch" }
  switch (reference?.effect) {
    case "passes":
      return {
        ...row,
        verdict: "pass",
        tone: "good",
        text: "As it should: work that solves the task passes.",
      }
    case "fails":
      return {
        ...row,
        verdict: "fail",
        tone: "bad",
        text: `It does not pass, so the task cannot be accepted: ${reference.says}.`,
      }
    case "not_known":
      return {
        ...row,
        verdict: null,
        tone: "unknown",
        text: `Not known, so it cannot be accepted: ${reference.says}.`,
      }
    default:
      return { ...row, verdict: null, tone: "unknown", text: "Not tried yet." }
  }
}
