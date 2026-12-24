import { memo, useMemo, useState } from "react"

import { newestMarks, NotDrawnCount } from "@/components/sift/newestMarks"
import {
  nextMarkByPosition,
  useMarkNavigation,
} from "@/components/sift/charts/useMarkNavigation"
import { Tile } from "@/components/sift/Tile"
import { useTrialHoverCard } from "@/components/sift/useTrialHoverCard"
import { VerdictMark } from "@/components/sift/VerdictMark"
import { Button } from "@/components/ui/button"
import type { Summary, TrialListItem, TrialVerdict } from "@/lib/api"
import { type Finding, findFindings, findingsNote } from "@/lib/data/findings"
import { groupBy } from "@/lib/data/groupBy"
import { useFilters } from "@/lib/filters"
import { navigate, trialPath } from "@/lib/route"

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
  const { hoverProps, card } = useTrialHoverCard(trials)

  return (
    <Tile
      data-block="failures.findings"
      title="Findings"
      actions={<Totals trials={trials} />}
    >
      <div {...hoverProps}>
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
            <span className="text-4xl font-bold tracking-tighter text-pass">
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
      {card}
    </Tile>
  )
}

/** The trials by verdict. Its marks are the legend of the strips. */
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

// Memoised because the hover card's state is the tile's: each mark the pointer crosses would
// otherwise render every strip again.
const FindingRow = memo(function FindingRow({ finding }: { finding: Finding }) {
  const { id, statement, detail, notPassed, tag } = finding

  function openFirst() {
    const { task, config_slug, trial_id } = notPassed[0]
    navigate(trialPath(task, config_slug, trial_id), { finding: id })
  }

  return (
    <li
      data-finding-id={id}
      className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-6 gap-y-3 border-b border-line py-4 @min-[880px]:grid-cols-[minmax(0,5fr)_minmax(0,6fr)_minmax(0,2fr)_9rem]"
    >
      <div className="col-span-2 min-w-0 @min-[880px]:col-span-1">
        <h3 className="text-base break-words">{statement}</h3>
        <p className="mt-1 text-xs break-words text-muted">{detail}</p>
      </div>
      <Strip finding={finding} />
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
})

/** The trial's place among its task's trials in a config's group, which is in run order. */
const repeatOf = (group: TrialListItem[], trial: TrialListItem) =>
  group.filter((other) => other.task === trial.task).indexOf(trial) + 1

/**
 * One mark for each trial of the finding, a group for each config. The marks are one tab
 * stop: Left, Right, Home and End move between them.
 */
function Strip({ finding }: { finding: Finding }) {
  const groups = [...groupBy(finding.trials, (trial) => trial.config_slug)].map(
    ([config, own]) => ({ config, own, ...newestMarks(own) })
  )
  const { tabIndexOf, navigationProps } = useMarkNavigation(
    groups.flatMap(({ drawn }) => drawn.map((trial) => trial.trial_id)),
    nextMarkByPosition
  )
  return (
    <div
      role="group"
      aria-label={`Trials: ${finding.statement}`}
      className="col-span-2 min-w-0 @min-[880px]:col-span-1"
      {...navigationProps}
    >
      {/* The one row that Left, Right, Home and End stay inside. */}
      <div
        data-mark-row
        className="flex flex-wrap items-center gap-x-3 gap-y-1"
      >
        {groups.map(({ config, own, drawn, notDrawn }) => (
          <div key={config} title={config} className="flex items-center gap-1">
            <NotDrawnCount count={notDrawn} />
            <ul className="flex flex-wrap gap-[3px]">
              {drawn.map((trial) => (
                <li
                  key={trial.trial_id}
                  data-mark-id={trial.trial_id}
                  data-trial-id={trial.trial_id}
                  className="flex"
                >
                  <VerdictMark
                    verdict={trial.verdict}
                    size={10}
                    subject={`${trial.task}, ${config}, repeat ${repeatOf(own, trial)}`}
                    tabIndex={tabIndexOf(trial.trial_id)}
                    hasHoverCard
                    onClick={() =>
                      navigate(trialPath(trial.task, config, trial.trial_id))
                    }
                  />
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
    </div>
  )
}
