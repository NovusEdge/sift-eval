import type { ProposalExample, ProposalRevision } from "@/lib/api"

import { counted } from "./outcomes"

export type KnownEffect = ProposalRevision["known"][number]

export type KnownGroups = {
  /** Right today and wrong after the change, by an answer that a person confirmed. */
  broken: KnownEffect[]
  /** The same by an answer that only an agent suggested, so it may be the answer that is wrong. */
  brokenUnconfirmed: KnownEffect[]
  notKnown: KnownEffect[]
  notBroken: number
}

export function knownGroups(known: readonly KnownEffect[]): KnownGroups {
  const breaks = known.filter(({ effect }) => effect === "breaks")
  return {
    broken: breaks.filter(({ suggested }) => !suggested),
    brokenUnconfirmed: breaks.filter(({ suggested }) => suggested),
    notKnown: known.filter(({ effect }) => effect === "not_known"),
    notBroken: known.filter(({ effect }) => effect === "none").length,
  }
}

/** How many trials accepting can make known runs of. The server leaves the other examples out:
 * where the check does not answer as the agent said, either can be wrong. */
export function trialsToKeep(
  examples: readonly Pick<
    ProposalExample,
    "task" | "config_slug" | "trial_id" | "outcome" | "dropped"
  >[]
): number {
  const kept = examples.filter(
    ({ outcome, dropped }) => outcome === "right" && !dropped
  )
  return new Set(
    kept.map(({ task, config_slug, trial_id }) =>
      [task, config_slug, trial_id].join("/")
    )
  ).size
}

export const knownRunName = ({
  task,
  name,
}: Pick<KnownEffect, "task" | "name">) => `${task}/${name}`

/** What the server says of one, as sentences: "Check 'docs' would answer pass, and fail is right." */
export const saidOf = ({ says }: Pick<KnownEffect, "says">): string[] =>
  says.map(
    (said) =>
      `${said.charAt(0).toUpperCase()}${said.slice(1).replace(/\.$/, "")}.`
  )

/** The runs that the lists leave out, or null when there are none. */
export function notBrokenSentence({
  broken,
  brokenUnconfirmed,
  notKnown,
  notBroken,
}: KnownGroups): string | null {
  if (notBroken === 0) return null
  const isRest = broken.length + brokenUnconfirmed.length + notKnown.length > 0
  if (notBroken === 1) {
    return isRest
      ? "It does not break the other known run."
      : "It does not break the eval's known run."
  }
  return isRest
    ? `It breaks none of the other ${counted(notBroken, "known run")}.`
    : `It breaks none of the eval's ${counted(notBroken, "known run")}.`
}
