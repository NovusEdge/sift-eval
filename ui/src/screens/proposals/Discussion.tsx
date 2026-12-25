import { PickTags } from "@/components/sift/PickTags"
import type { Proposal, ProposalRevision } from "@/lib/api"
import { Link, trialPath } from "@/lib/route"
import { useNow } from "@/lib/useNow"

import { namedTrials, reasonParts, threadEntries } from "./page"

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
          : "This sentence is not in intent.md."}
      </p>
    </section>
  )
}

export function Reason({ revision }: { revision: ProposalRevision }) {
  return (
    <section>
      <h2 className={HEADING}>Why</h2>
      <p className="leading-relaxed wrap-anywhere whitespace-pre-wrap">
        {reasonParts(revision.reason, namedTrials(revision)).map(
          ({ text, trial }, index) =>
            trial ? (
              <Link
                key={index}
                to={trialPath(trial.task, trial.config_slug, trial.trial_id)}
                className="font-mono text-xs underline decoration-muted underline-offset-3"
              >
                {text}
              </Link>
            ) : (
              text
            )
        )}
      </p>
    </section>
  )
}

export function Comments({ proposal }: { proposal: Proposal }) {
  const now = useNow()
  return (
    <section>
      <h2 className={HEADING}>Comments</h2>
      <ol className="flex flex-col gap-3.5">
        {threadEntries(proposal, now).map((entry, index) => (
          <li key={index}>
            <p className="flex flex-wrap items-baseline gap-x-2.5 gap-y-0.5 wrap-anywhere">
              <span className="font-medium">{entry.who}</span>
              <span className="text-xs text-muted">{entry.what}</span>
            </p>
            {entry.text && (
              <p className="mt-1 leading-relaxed wrap-anywhere whitespace-pre-wrap">
                {entry.text}
              </p>
            )}
            {entry.picks.length > 0 && (
              <div className="mt-2">
                <PickTags picks={entry.picks} />
              </div>
            )}
          </li>
        ))}
      </ol>
    </section>
  )
}
