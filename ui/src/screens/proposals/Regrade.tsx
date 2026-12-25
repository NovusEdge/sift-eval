import { CopyText } from "@/components/sift/CopyText"
import type { Proposal, ProposalRevision } from "@/lib/api"

import { Notice } from "./effect/Notice"
import { VerdictChangeRows } from "./effect/VerdictChangeRows"
import { regradeSummary } from "./regrade"
import { WorkProgress } from "./WorkProgress"

/** What an accepted change still has to do to the saved grades, and what it did. */
export function Regrade({
  proposal,
  revision,
  agent,
  command,
}: {
  proposal: Proposal
  revision: ProposalRevision
  /** The connected agent's name, or null when none serves this eval. */
  agent: string | null
  command: string | null
}) {
  const { regrade_scope, regrade_progress: progress } = proposal
  if (!regrade_scope) {
    return (
      <Notice tone="info" title="The grader has changed again since">
        <p>What this change alone did to your results can no longer be told.</p>
      </Notice>
    )
  }
  if (!progress) {
    return (
      <Notice tone="info" title="The saved trials still have their old grades">
        <p>
          {agent
            ? `${agent} starts the regrade when it next calls sift, or start it yourself:`
            : "Start the regrade yourself:"}
        </p>
        {command && (
          <div className="mt-2">
            <CopyText text={command} />
          </div>
        )}
      </Notice>
    )
  }
  const { lead, basis } = regradeSummary(progress, revision.preview)
  return (
    <>
      {progress.remaining > 0 && (
        <WorkProgress
          title="Grading the saved trials again"
          done={progress.trials - progress.remaining}
          total={progress.trials}
          note={
            agent
              ? `${agent} runs it. You can leave this page.`
              : "You can leave this page."
          }
        />
      )}
      <section className="flex flex-col gap-4 text-sm">
        <div>
          <h2 className="mb-2.5 text-base font-medium">
            What it did to your results
          </h2>
          <p className="leading-relaxed">
            <span className="font-medium">{lead}</span>{" "}
            <span className="text-muted">{basis}</span>
          </p>
        </div>
        {progress.changes.length > 0 && (
          <VerdictChangeRows changes={progress.changes} />
        )}
      </section>
    </>
  )
}
