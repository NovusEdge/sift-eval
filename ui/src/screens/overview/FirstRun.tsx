import type { ReactNode } from "react"

import { CopyText } from "@/components/sift/CopyText"
import type { EvalEntry } from "@/lib/api"
import { firstRunCommands } from "@/lib/data/newEval"
import { cn } from "@/lib/utils"

/** The first screen of an eval with no trials: what a person does to get some. */
export function FirstRun({ entry }: { entry: EvalEntry }) {
  const { guide, run, report } = firstRunCommands(entry)
  const tasks = entry.task_count
  return (
    <ol className="flex w-full max-w-3xl flex-col gap-4">
      <Step number={1} title="Write tasks" isNext>
        <p className="text-muted">
          <span className="font-mono text-text">{tasks ?? "?"}</span>{" "}
          {tasks === 1 ? "task" : "tasks"}
        </p>
        <p className="text-muted">
          {entry.guide_path
            ? "Give this guide to your agent"
            : "Give your agent what this prints"}
        </p>
        <CopyText text={guide} />
      </Step>
      <Step number={2} title="Run">
        <p className="text-muted">0 trials</p>
        <CopyText text={run} />
      </Step>
      <Step number={3} title="Read results">
        <p className="text-muted">Here or in the terminal</p>
        <CopyText text={report} />
      </Step>
    </ol>
  )
}

function Step({
  number,
  title,
  isNext = false,
  children,
}: {
  number: number
  title: string
  isNext?: boolean
  children: ReactNode
}) {
  return (
    <li
      aria-current={isNext ? "step" : undefined}
      className={cn(
        "flex gap-4 rounded-sm border bg-surface p-6 text-sm",
        isNext ? "border-accent" : "border-line"
      )}
    >
      <span
        aria-hidden
        className={cn(
          "flex size-7 shrink-0 items-center justify-center rounded-sm bg-raised font-mono",
          isNext ? "text-accent" : "text-muted"
        )}
      >
        {number}
      </span>
      <div className="flex min-w-0 flex-1 flex-col gap-3">
        <h2 className="flex h-7 items-center text-base font-medium">{title}</h2>
        {children}
      </div>
    </li>
  )
}
