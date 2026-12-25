import { CopyText } from "@/components/sift/CopyText"
import type { ProposalPreview, ProposalRevision } from "@/lib/api"
import { evalIn, usePathname } from "@/lib/route"
import { useAgentsData } from "@/shell/connectedAgents"

import { regradeCommand } from "../commands"

import { triedChecks } from "./answers"
import { Notice } from "./Notice"
import {
  changeSentences,
  comparedSentence,
  counted,
  differingGraded,
} from "./outcomes"
import { Section } from "./parts"
import { taskRows } from "./rows"
import { TaskChangeTable } from "./TaskChangeTable"

type EffectProps = {
  revision: ProposalRevision
  /** For the regrade command: as `graderToName` gives it. */
  grader?: string | null
}

export function ProposalEffect(props: EffectProps) {
  return (
    <Section title="What it does to your results">
      <Effect {...props} />
    </Section>
  )
}

function Effect({ revision: { preview, evidence }, grader }: EffectProps) {
  if (preview.not_possible) {
    const tried = triedChecks(evidence)
    return tried.length > 0 ? (
      <Notice
        title={`Known for the ${counted(tried[0].trials, "trial")} tried`}
      >
        {tried.map(({ check, answers }) => (
          <p key={check}>
            {check} answers {answers}.
          </p>
        ))}
        <p>The verdicts of the saved trials show once they are graded again.</p>
      </Notice>
    ) : (
      <Notice tone="warn" title="No preview">
        {preview.not_possible}
      </Notice>
    )
  }
  const { compared, stale, needs_skipped_check, not_reached } = preview
  const saved = compared + stale + needs_skipped_check + not_reached
  if (saved === 0) {
    return <p className="text-muted">No saved trial to compare.</p>
  }
  if (compared === 0) return <UnknownEffect preview={preview} grader={grader} />

  const rows = taskRows(preview.changes, preview.per_task)
  const unchanged = preview.per_task.length - rows.length
  return (
    <>
      <Lead preview={preview} />
      {rows.length > 0 && (
        <div className="mt-4">
          <TaskChangeTable rows={rows} />
        </div>
      )}
      {rows.length > 0 && unchanged > 0 && (
        <p className="mt-3 text-muted">
          {unchanged === 1
            ? "1 other task keeps every verdict."
            : `${unchanged} other tasks keep every verdict.`}
        </p>
      )}
    </>
  )
}

function Lead({ preview }: { preview: ProposalPreview }) {
  const graded = differingGraded(preview)
  const changes = changeSentences(preview.changes)
  const nothing =
    graded.length > 0
      ? "No trial changes between pass and fail."
      : "No verdict changes."
  const { by_another_sift: byAnother, compared } = preview
  const graders =
    byAnother === compared ? `the ${compared}` : `${byAnother} of them`
  return (
    <p className="leading-relaxed">
      <span className="font-medium">{changes.join(" ") || nothing}</span>{" "}
      <span className="text-muted">
        {comparedSentence(preview)}
        {byAnother > 0 &&
          ` Another version of sift graded ${graders}, so a regrade can change more verdicts than these.`}
        {graded.length > 0 && ` ${changeSentences(graded, "graded").join(" ")}`}
      </span>
    </p>
  )
}

function UnknownEffect({
  preview,
  grader,
}: {
  preview: ProposalPreview
  grader?: string | null
}) {
  const pathname = usePathname()
  const { evals } = useAgentsData()
  const path = evals.find((entry) => entry.name === evalIn(pathname))?.path
  // Only a grade by an older grader is mended by grading again.
  const isAllStale =
    preview.needs_skipped_check === 0 && preview.not_reached === 0
  return (
    <Notice tone="warn" title="The effect is not known">
      {isAllStale ? (
        <>
          <p className="mb-2">
            {preview.stale === 1
              ? "The only saved grade was"
              : `All ${counted(preview.stale, "saved grade")} were`}{" "}
            made by an older version of this grader. Grade the trials again to
            compare them.
          </p>
          {path && grader !== null && (
            <CopyText text={regradeCommand(path, grader)} />
          )}
        </>
      ) : (
        comparedSentence(preview)
      )}
    </Notice>
  )
}
