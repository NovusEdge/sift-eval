import { ChevronRight } from "lucide-react"
import { useId, useState } from "react"

import { Tag } from "@/components/sift/Tag"
import { Button } from "@/components/ui/button"
import {
  confirmKnownRun,
  fetchKnownRun,
  type KnownRunDetail,
  type KnownRunEntry,
} from "@/lib/api"
import { useApi } from "@/lib/useApi"
import { cn } from "@/lib/utils"
import { CappedText } from "@/screens/trial/CappedText"
import { DiffFiles } from "@/screens/trial/DiffFiles"
import { fileDiffs } from "@/screens/trial/trialSteps"

import { rightAnswer } from "./knownRuns"

/** One task's trials whose right answer is known, each opening to what the agent did in it. */
export function KnownRunList({
  runs,
  onConfirmed,
}: {
  runs: KnownRunEntry[]
  onConfirmed: () => void
}) {
  return (
    <section aria-label="Known runs" className="flex flex-col gap-2 text-sm">
      <h3 className="font-medium">Known runs</h3>
      <ul className="flex flex-col divide-y divide-line rounded-lg border border-line">
        {runs.map((run) => (
          <KnownRun key={run.name} run={run} onConfirmed={onConfirmed} />
        ))}
      </ul>
    </section>
  )
}

function KnownRun({
  run,
  onConfirmed,
}: {
  run: KnownRunEntry
  onConfirmed: () => void
}) {
  const [isOpen, setIsOpen] = useState(false)
  const detailId = useId()
  return (
    <li className="flex min-w-0 flex-col gap-3 px-4 py-3">
      <button
        type="button"
        aria-expanded={isOpen}
        aria-controls={isOpen ? detailId : undefined}
        onClick={() => setIsOpen(!isOpen)}
        className="flex cursor-pointer items-start gap-3 rounded-sm text-left leading-normal outline-ring focus-visible:outline-2"
      >
        <ChevronRight
          aria-hidden
          className={cn(
            "mt-0.5 size-4 shrink-0 text-muted",
            isOpen && "rotate-90"
          )}
        />
        <span className="min-w-0 flex-1 wrap-anywhere">
          <span className="flex flex-wrap items-center gap-2">
            <span className="font-mono">{run.name}</span>
            {run.suggested && (
              <Tag className="border-undecided font-sans text-undecided">
                to confirm
              </Tag>
            )}
          </span>
          <span className="block">{rightAnswer(run)}</span>
          <span className="block text-muted">Reason given: {run.why}</span>
        </span>
      </button>
      {isOpen && (
        <div id={detailId} className="min-w-0 pl-7">
          <Detail run={run} onConfirmed={onConfirmed} />
        </div>
      )}
    </li>
  )
}

function Detail({
  run,
  onConfirmed,
}: {
  run: KnownRunEntry
  onConfirmed: () => void
}) {
  const { data, error, refetch } = useApi(
    () => fetchKnownRun(run),
    [run.task, run.name],
    { refetchOnFocus: true }
  )
  if (!data) {
    return (
      <p role={error ? "alert" : undefined} className="text-muted">
        {error ? error.message : "Loading"}
      </p>
    )
  }
  const files = fileDiffs(data.diff)
  return (
    <div className="flex min-w-0 flex-col gap-4">
      <div className="flex min-w-0 flex-col gap-3">
        {files.length > 0 ? (
          <DiffFiles files={files} />
        ) : (
          <p className="text-muted">It changed no file.</p>
        )}
      </div>
      {data.output.trim() && (
        <div className="rounded-lg border border-line px-3 py-2 text-xs leading-5">
          <CappedText text={data.output} />
        </div>
      )}
      {data.suggested && (
        <Confirm
          run={data}
          onConfirmed={() => {
            refetch((held) => ({ ...held, suggested: false }))
            onConfirmed()
          }}
          onRefused={() => refetch()}
        />
      )}
    </div>
  )
}

function Confirm({
  run,
  onConfirmed,
  onRefused,
}: {
  run: KnownRunDetail
  onConfirmed: () => void
  onRefused: () => void
}) {
  const [isSending, setIsSending] = useState(false)
  const [problem, setProblem] = useState<string | null>(null)

  async function confirm() {
    if (run.digest === null) return
    setIsSending(true)
    setProblem(null)
    try {
      await confirmKnownRun(run, run.digest)
      onConfirmed()
    } catch (error) {
      setProblem(error instanceof Error ? error.message : String(error))
      // It can have changed since it was read.
      onRefused()
    } finally {
      setIsSending(false)
    }
  }

  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-t border-line pt-3">
      <p className="min-w-0 flex-1 basis-72 leading-normal">
        <span className="font-medium">An agent suggested this run.</span>{" "}
        <span className="text-muted">
          Once you confirm it, a grader that answers otherwise is wrong. If the
          answer is wrong, delete known/{run.task}/{run.name}.
        </span>
      </p>
      <Button onClick={confirm} disabled={isSending || run.digest === null}>
        Confirm
      </Button>
      {problem && (
        <p role="alert" className="w-full">
          Not confirmed: {problem}
        </p>
      )}
    </div>
  )
}
