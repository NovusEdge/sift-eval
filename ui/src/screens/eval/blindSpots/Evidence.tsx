import { useState } from "react"

import {
  formatDayTime,
  gradingErrors,
  withoutGrade,
} from "@/components/sift/format"
import { SplitBar } from "@/components/sift/SplitBar"
import { VerdictMark } from "@/components/sift/VerdictMark"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"
import {
  type EvidenceDiff,
  type EvidenceTrial,
  fetchEvidence,
  type UndecidedFilters,
  type VerdictCounts,
} from "@/lib/api"
import {
  type LineKind,
  printable,
  type UndecidedLine,
} from "@/lib/data/undecided"
import { Link, trialPath } from "@/lib/route"
import { useApi } from "@/lib/useApi"
import { DiffLineList } from "@/screens/failures/DiffLineList"
import { diffLines } from "@/screens/failures/diffLines"
import { Warning } from "@/screens/failures/Warning"
import { ScreenError } from "@/shell/ScreenFrame"

import { callLine } from "./callLine"

/** What the trials of one task show of a line's behaviour. */
export function Evidence({
  line,
  filters,
}: {
  line: UndecidedLine
  filters: UndecidedFilters
}) {
  const [chosenTask, setChosenTask] = useState(line.tasks[0].task)
  // The list loads again on focus and can come back without the chosen task.
  const shownTask =
    line.tasks.find(({ task }) => task === chosenTask) ?? line.tasks[0]
  const { task } = shownTask
  const evidence = useApi(
    () => fetchEvidence(task, line.behaviour, filters),
    [task, line.behaviour, filters],
    { refetchOnFocus: true }
  )

  return (
    <div className="flex flex-col gap-4 py-2 text-sm whitespace-normal">
      {line.tasks.length > 1 && (
        <ToggleGroup
          aria-label="Task"
          variant="outline"
          spacing={1}
          className="flex-wrap"
          value={[task]}
          // Pressing the chosen task again would clear it; one is always chosen.
          onValueChange={([chosen]) => chosen && setChosenTask(chosen)}
        >
          {line.tasks.map((each) => (
            <ToggleGroupItem
              key={each.task}
              value={each.task}
              className="font-mono font-normal text-muted aria-pressed:bg-raised aria-pressed:text-text"
            >
              {each.task}
            </ToggleGroupItem>
          ))}
        </ToggleGroup>
      )}
      <div className="flex flex-wrap gap-8">
        <Split
          title="trials that show it"
          trials={shownTask.trials}
          verdicts={shownTask.verdicts}
        />
        <Split
          title="all trials of the task"
          trials={shownTask.taskTrials}
          verdicts={shownTask.taskVerdicts}
        />
      </div>
      {evidence.error && (
        <ScreenError
          title="Could not load the evidence"
          error={new Error(printable(evidence.error.message))}
        />
      )}
      {evidence.loading && (
        <p role="status" className="text-muted">
          Loading
        </p>
      )}
      {evidence.data?.trial_count === 0 && (
        <p className="text-muted">No trial shows this behaviour any more.</p>
      )}
      {evidence.data && evidence.data.trials.length > 0 && (
        <ul className="flex flex-col gap-4">
          {evidence.data.trials.map((trial) => (
            <Trial
              key={`${trial.config_slug}/${trial.trial_id}`}
              task={task}
              trial={trial}
              kind={line.kind}
            />
          ))}
        </ul>
      )}
    </div>
  )
}

function Split({
  title,
  trials,
  verdicts,
}: {
  title: string
  trials: number
  verdicts: VerdictCounts
}) {
  const { pass, uncertain, fail, error, ungraded } = verdicts
  const counts = [
    `${pass} passed`,
    `${uncertain} undecided`,
    `${fail} failed`,
    error > 0 && gradingErrors(error),
    ungraded > 0 && withoutGrade(ungraded),
  ].filter(Boolean)
  return (
    <div className="w-72">
      <p>
        {title} <span className="font-mono text-muted">{trials}</span>
      </p>
      <SplitBar passed={pass} undecided={uncertain} failed={fail} />
      <p className="text-xs text-muted">{counts.join(", ")}</p>
    </div>
  )
}

function Trial({
  task,
  trial,
  kind,
}: {
  task: string
  trial: EvidenceTrial
  kind: LineKind
}) {
  const startedAt = formatDayTime(trial.started_at)
  const which = `${trial.config_slug}, ${startedAt}`
  return (
    <li className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-3">
        <VerdictMark verdict={trial.verdict} />
        <span className="font-mono break-all">{trial.config_slug}</span>
        <span className="font-mono text-muted">{startedAt}</span>
        {trial.record_gaps.map((gap) => (
          <Warning key={gap}>{printable(gap)}</Warning>
        ))}
        <Link
          to={trialPath(task, trial.config_slug, trial.trial_id)}
          aria-label={`Open the trial of ${which}`}
          className="text-accent hover:underline"
        >
          Open trial
        </Link>
      </div>
      {kind === "tool" && <Calls trial={trial} />}
      {kind === "file" && (
        <FileChange diff={trial.diff ?? null} label={`Diff of ${which}`} />
      )}
    </li>
  )
}

function Calls({ trial }: { trial: EvidenceTrial }) {
  const { calls = [], call_count: total = calls.length } = trial
  const shownNote = total > calls.length ? `, the first ${calls.length}` : ""
  return (
    <div className="flex flex-col gap-1">
      <p className="text-xs text-muted">
        {total} {total === 1 ? "call" : "calls"}
        {shownNote}
      </p>
      {calls.map((call, index) => (
        <p key={index} className="font-mono text-xs break-all">
          {printable(callLine(call))}
          {call.truncated && <span className="text-muted"> (cut short)</span>}
        </p>
      ))}
    </div>
  )
}

function FileChange({
  diff,
  label,
}: {
  diff: EvidenceDiff | null
  label: string
}) {
  if (!diff) {
    return <p className="text-muted">The saved diff does not hold this file.</p>
  }
  return (
    <div className="flex flex-col gap-1">
      <p className="text-xs text-muted">
        <span className="font-mono">
          +{diff.added} -{diff.removed}
        </span>
        {diff.renamed_from !== null && (
          <span className="break-all whitespace-pre-wrap">
            {" "}
            renamed from {printable(diff.renamed_from)}
          </span>
        )}
      </p>
      <DiffBody diff={diff} label={label} />
    </div>
  )
}

function DiffBody({ diff, label }: { diff: EvidenceDiff; label: string }) {
  if (diff.binary) {
    return <p className="text-muted">Binary file, no lines to show.</p>
  }
  if (diff.lines.length === 0) {
    return <p className="text-muted">The diff has no lines to show.</p>
  }
  return (
    <>
      <DiffLineList lines={diffLines(diff.lines.join("\n"))} label={label} />
      {diff.truncated && (
        <p className="text-xs text-muted">The diff is cut short here.</p>
      )}
    </>
  )
}
