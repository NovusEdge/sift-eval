const REASON_TEXT: Record<string, string | undefined> = {
  stale: "stale, the grader has changed since",
  undecided: "undecided",
  "few-trials": "graded in all, too few to rely on",
}

/**
 * How a `TrustReason` reads after its count. A reason without a text of its own, such as a
 * gap in the server's records, shows as is.
 */
export const reasonText = (reason: string) => REASON_TEXT[reason] ?? reason
