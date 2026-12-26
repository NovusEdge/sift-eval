import { useMemo, useState } from "react"

import { SplitLine } from "@/components/sift/SplitLine"
import { Tile } from "@/components/sift/Tile"
import { VerdictMark } from "@/components/sift/VerdictMark"
import { Button } from "@/components/ui/button"
import { pickable } from "@/composer/pickable"
import { findingPick } from "@/composer/picks"
import type { Summary, TrialListItem, TrialVerdict } from "@/lib/api"
import { type Finding, findFindings, findingsNote } from "@/lib/data/findings"
import { useFilters } from "@/lib/filters"
import { navigate, trialPath, useSearch } from "@/lib/route"
import { cn } from "@/lib/utils"
import { useOverviewBatch } from "@/shell/useOverviewBatch"

import {
  detailBeside,
  type FindingCounts,
  findingCounts,
} from "./findingCounts"

const AT_FIRST = 6

/** What the filtered trials say, one row for each finding, with the trials behind it. */
export function FindingsTile({
  trials,
  summary,
}: {
  trials: TrialListItem[]
  summary: Summary
}) {
  const {
    filters: { config, task },
  } = useFilters()
  const { findings, note } = useMemo(() => {
    const findings = findFindings(trials, summary, { config, task })
    return { findings, note: findingsNote(trials, findings) }
  }, [trials, summary, config, task])
  const allPassed =
    trials.length > 0 && trials.every(({ verdict }) => verdict === "pass")
  const [showsAll, setShowsAll] = useState(false)
  const shown = showsAll ? findings : findings.slice(0, AT_FIRST)
  const more = findings.length - shown.length

  return (
    <Tile title="Findings" actions={<Totals trials={trials} />}>
      <div>
        {findings.length > 0 && (
          <ul className="border-t border-line">
            {shown.map((finding) => (
              <FindingRow key={finding.id} finding={finding} />
            ))}
          </ul>
        )}
        {more > 0 && (
          <Button
            variant="outline"
            size="sm"
            className="mt-4 mr-4"
            onClick={() => setShowsAll(true)}
          >
            Show {more} more
          </Button>
        )}
        {allPassed ? (
          <p className="mt-4 flex items-baseline gap-3">
            <span className="text-4xl font-bold tracking-tight text-pass">
              100%
            </span>
            <span className="text-muted">
              {trials.length === 1
                ? "the 1 trial passed"
                : `all ${trials.length} trials passed`}
            </span>
          </p>
        ) : (
          note && <p className="mt-4 text-muted">{note}</p>
        )}
      </div>
    </Tile>
  )
}

/** The trials under the filters, by verdict. */
function Totals({ trials }: { trials: TrialListItem[] }) {
  const count = (...verdicts: TrialVerdict[]) =>
    trials.filter((trial) => verdicts.includes(trial.verdict)).length
  const parts = [
    { mark: "pass" as const, label: "passed", count: count("pass") },
    { mark: "fail" as const, label: "failed", count: count("fail") },
    {
      mark: "uncertain" as const,
      label: "undecided",
      count: count("uncertain"),
    },
    {
      mark: "ungraded" as const,
      label: "no verdict",
      count: count("ungraded", "error"),
    },
  ].filter((part) => part.count > 0)
  return (
    <p className="flex flex-wrap items-center justify-end gap-x-4 gap-y-1 font-mono text-xs text-muted">
      <span>
        {trials.length} {trials.length === 1 ? "trial" : "trials"}
      </span>
      {parts.map(({ mark, label, count }) => (
        <span key={label} className="flex items-center gap-1.5">
          <span aria-hidden className="flex">
            <VerdictMark verdict={mark} size={10} />
          </span>
          {count} {label}
        </span>
      ))}
    </p>
  )
}

function FindingRow({ finding }: { finding: Finding }) {
  const { id, statement, notPassed, tag } = finding
  const search = useSearch()
  const counts = findingCounts(finding.trials)
  const detail = detailBeside(finding.detail, counts.said)
  const { withShownBatch } = useOverviewBatch()

  function openFirst() {
    const { task, config_slug, trial_id } = notPassed[0]
    // The batch goes along, or the trial's previous and next walk every batch.
    navigate(trialPath(task, config_slug, trial_id), {
      finding: id,
      filters: withShownBatch({}),
    })
  }

  return (
    <li
      // The same finding has other trials under other filters.
      {...pickable(`finding:${id}${search}`, () =>
        findingPick(statement, finding.trials)
      )}
      className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-6 gap-y-3 border-b border-line py-4 @min-[880px]:grid-cols-[minmax(0,5fr)_minmax(0,6fr)_minmax(0,2fr)_9rem]"
    >
      <div className="col-span-2 min-w-0 @min-[880px]:col-span-1">
        <h3 className="text-base break-words">{statement}</h3>
        {detail && (
          <p className="mt-1 text-xs break-words text-muted">{detail}</p>
        )}
      </div>
      <Outcome counts={counts} />
      <p className="min-w-0 font-mono text-xs break-words text-muted">
        {tag?.check && <span className="block">{tag.check}</span>}
        {tag?.text}
      </p>
      {notPassed.length > 0 && (
        <Button
          variant="secondary"
          className="col-start-2 justify-self-end @min-[880px]:col-start-4"
          onClick={openFirst}
        >
          Open {notPassed.length} {notPassed.length === 1 ? "trial" : "trials"}
        </Button>
      )}
    </li>
  )
}

/** How a finding's trials came out: one bar, with the count in words beside it. */
function Outcome({ counts }: { counts: FindingCounts }) {
  const { passed, failed, undecided, graded, said } = counts
  return (
    <div className="col-span-2 flex min-w-0 items-center gap-3 @min-[880px]:col-span-1">
      <SplitLine
        // Nothing graded: a dashed empty track, so it does not read as "all failed".
        className={cn(
          "min-w-24 flex-1",
          graded === 0 && "border border-dashed border-muted bg-transparent"
        )}
        parts={[
          { outcome: "passed", count: passed, color: "bg-pass" },
          { outcome: "undecided", count: undecided, color: "bg-undecided" },
          { outcome: "failed", count: failed, color: "bg-fail" },
        ]}
      />
      <span className="shrink-0 font-mono text-xs whitespace-nowrap">
        {said}
      </span>
    </div>
  )
}
