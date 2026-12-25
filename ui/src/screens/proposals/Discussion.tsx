import type { ProposalRevision } from "@/lib/api"
import { Link, trialPath } from "@/lib/route"

import { namedTrials, reasonParts, type TrialRef } from "./page"

const HEADING = "mb-2.5 text-base font-medium"

/** What the person asked for, when the agent gave a sentence. */
export function Asked({ revision }: { revision: ProposalRevision }) {
  if (!revision.sentence) return null
  return (
    <section>
      <h2 className={HEADING}>What you asked for</h2>
      <blockquote className="rounded-xl bg-raised px-3.5 py-3 leading-relaxed wrap-anywhere whitespace-pre-wrap">
        {revision.sentence}
      </blockquote>
      <p className="mt-2 text-xs text-muted">
        {revision.sentence_in_intent
          ? "This sentence is in intent.md."
          : revision.adds_sentence_to_intent
            ? "This change adds the sentence to intent.md."
            : "This sentence is not in intent.md."}
      </p>
    </section>
  )
}

/** What an agent wrote, with each id of a trial among `trials` as a link to that trial. */
export function AgentText({
  text,
  trials,
}: {
  text: string
  trials: readonly TrialRef[]
}) {
  return (
    <p className="leading-relaxed wrap-anywhere whitespace-pre-wrap">
      {reasonParts(text, trials).map((part, index) =>
        part.trial ? (
          <Link
            key={index}
            to={trialPath(
              part.trial.task,
              part.trial.config_slug,
              part.trial.trial_id
            )}
            className="font-mono text-xs whitespace-nowrap underline decoration-muted underline-offset-3"
          >
            {part.text}
          </Link>
        ) : part.isCode ? (
          <code
            key={index}
            className="rounded-sm bg-line/60 px-1 py-0.5 font-mono text-[0.85em]"
          >
            {part.text}
          </code>
        ) : (
          part.text
        )
      )}
    </p>
  )
}

export function Reason({ revision }: { revision: ProposalRevision }) {
  return (
    <section>
      <h2 className={HEADING}>Why</h2>
      <AgentText text={revision.reason} trials={namedTrials(revision)} />
    </section>
  )
}
