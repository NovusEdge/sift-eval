import type { KnownRunEntry } from "@/lib/api"

/** What the grader has to say of it: "The trial has to fail. Check tests has to answer fail." */
export function rightAnswer({
  verdict,
  checks,
}: Pick<KnownRunEntry, "verdict" | "checks">): string {
  const ofChecks = Object.entries(checks).map(
    ([name, answer]) => `Check ${name} has to answer ${answer}.`
  )
  return [
    ...(verdict ? [`The trial has to ${verdict}.`] : []),
    ...ofChecks,
  ].join(" ")
}

/** The words of the marks for runs that no person has confirmed, or null without any. */
export function waitingText(runs: readonly KnownRunEntry[]): string | null {
  const waiting = runs.filter(({ suggested }) => suggested).length
  if (waiting === 0) return null
  return waiting === 1
    ? "1 known run to confirm"
    : `${waiting} known runs to confirm`
}
