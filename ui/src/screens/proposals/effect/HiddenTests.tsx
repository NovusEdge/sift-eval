import type { Proposal, ProposalRevision } from "@/lib/api"
import { cn } from "@/lib/utils"

import { Section, Verdict } from "./parts"
import { noKnownGoodRow, nothingDoneRow, type TestRow } from "./testRows"

/** Whether proposed hidden tests measure anything, from runs whose answer is plain. */
export function HiddenTests({
  revision,
  tryout,
}: {
  revision: ProposalRevision
  /** Null for a revision that is not the last, whose try is gone. */
  tryout: Proposal["tryout"]
}) {
  if (!revision.hidden_tests) return null
  const rows = [
    nothingDoneRow(tryout?.nothing_done ?? null),
    noKnownGoodRow(revision),
  ].filter((row): row is TestRow => row !== null)
  return (
    <Section
      title={`Hidden tests of ${revision.hidden_tests.task}`}
      detail="Put in the workspace only when a trial is graded"
    >
      <dl className="divide-y divide-line rounded-xl border border-line">
        {rows.map(({ label, verdict, tone, text }) => (
          <div
            key={label}
            className="grid gap-x-4 gap-y-1 px-3.5 py-2.5 sm:grid-cols-[200px_minmax(0,1fr)]"
          >
            <dt className="text-muted">{label}</dt>
            <dd className="flex min-w-0 flex-col gap-1 leading-normal wrap-anywhere">
              {verdict && <Verdict verdict={verdict} />}
              <span
                className={cn(
                  tone === "bad" ? "font-medium text-fail" : "text-muted"
                )}
              >
                {text}
              </span>
            </dd>
          </div>
        ))}
      </dl>
    </Section>
  )
}
