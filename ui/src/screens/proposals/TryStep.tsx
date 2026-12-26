import { Button } from "@/components/ui/button"
import type { ProposalRevision, RegradeScope } from "@/lib/api"

import { notKnownText, trialsTried } from "./regrade"
import { ScopeTable } from "./ScopeTable"

/** The checks that have no answers yet, and the person's permission to run them. */
export function TryStep({
  revision,
  scope,
  trials,
  startedBy,
  blocked,
  onAllow,
}: {
  revision: ProposalRevision
  scope: RegradeScope
  trials: number
  startedBy: string
  blocked: string | null
  onAllow: () => void
}) {
  // With a preview, the section above already has the heading and says what is known.
  const isEffectUnknown = Boolean(revision.preview.not_possible)
  return (
    <section className="flex flex-col gap-4 text-sm">
      {isEffectUnknown && (
        <h2 className="text-base font-medium">What it does to your results</h2>
      )}
      <p className="leading-relaxed wrap-anywhere text-muted">
        {isEffectUnknown && (
          <span className="font-medium text-text">Not known yet. </span>
        )}
        {revision.new_task ? (
          "Read the files and the reference patch below, then let the agent try the task: it can be accepted only after a try."
        ) : (
          <>
            {notKnownText(revision, scope)}{" "}
            {revision.hidden_tests
              ? "Read the files below, then let the agent try them: they can be accepted only after a try."
              : "You can let the agent try it on a few trials first."}
          </>
        )}{" "}
        Each trial is graded in a copy that is thrown away, and no saved grade
        changes.
      </p>
      <ScopeTable
        trialsLabel="Trials tried"
        trials={trialsTried(trials, revision)}
        scope={scope}
        startedBy={startedBy}
      />
      <div className="flex flex-wrap items-center gap-3">
        <Button
          variant="outline"
          size="lg"
          className="px-3.5"
          disabled={blocked !== null}
          onClick={onAllow}
        >
          Allow the try
        </Button>
        {blocked && blocked !== "Sending" && (
          <p className="text-muted">{blocked}</p>
        )}
      </div>
    </section>
  )
}
