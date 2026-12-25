import { ChevronRight, Lock, UserRoundCheck } from "lucide-react"
import { Fragment, type MouseEvent, useId, useState } from "react"

import { formatPercent } from "@/components/sift/format"
import { ShareBar } from "@/components/sift/ShareBar"
import { SymbolButton } from "@/components/sift/SymbolButton"
import { Tag } from "@/components/sift/Tag"
import { TrustMark } from "@/components/sift/TrustMark"
import { pickable } from "@/composer/pickable"
import { countPick, promptPick } from "@/composer/picks"
import type { KnownRunEntry, TaskDefinition } from "@/lib/api"
import type { TrustWarning } from "@/lib/data/trust"
import { cn } from "@/lib/utils"

import type { TaskRate } from "./checkResults"
import { KnownRunList } from "./KnownRunList"
import { waitingText } from "./knownRuns"

/**
 * Expects a parent that names it, such as the drawer it is shown in. With `rates` each task
 * shows its pass rate, and the hidden tests are a mark by the name in place of a column.
 */
export function TaskTable({
  tasks,
  rates,
  known,
}: {
  tasks: TaskDefinition[]
  rates?: Rates
  known?: Known
}) {
  if (tasks.length === 0) {
    return <p className="text-sm text-muted">This eval defines no tasks.</p>
  }
  return (
    <table aria-label="Tasks" className="w-full text-left text-sm">
      <thead className="text-muted">
        <tr>
          <th className={cn("py-3 pr-4 font-normal", !rates && "w-2/5")}>
            Task
          </th>
          <th className="py-3 pr-4 font-normal">Tags</th>
          <th className={cn("py-3 pr-4 font-normal", !rates && "w-28")}>
            {rates ? "Pass rate" : "Hidden tests"}
          </th>
          <th className="w-6 py-3">
            <span className="sr-only">{known ? "Details" : "Prompt"}</span>
          </th>
        </tr>
      </thead>
      <tbody>
        {tasks.map((task) => (
          <TaskRows key={task.name} task={task} rates={rates} known={known} />
        ))}
      </tbody>
    </table>
  )
}

type MarkedRate = TaskRate & { warning: TrustWarning | null }

type Rates = {
  /** Null until the trials have loaded, and stays so if they fail to. */
  of: ReadonlyMap<string, MarkedRate> | null
  /** Off where every task has hidden tests or none has, which the heading says once. */
  marksHiddenTests: boolean
}

/** The trials whose right answer is known, shown under a task's prompt. */
type Known = {
  of: ReadonlyMap<string, KnownRunEntry[]>
  onConfirmed: () => void
}

function TaskRows({
  task: { name, prompt, tags, has_hidden_tests: hasHiddenTests },
  rates,
  known,
}: {
  task: TaskDefinition
  rates?: Rates
  known?: Known
}) {
  const knownRuns = known?.of.get(name) ?? []
  const waiting = waitingText(knownRuns)
  const [isOpen, setIsOpen] = useState(false)
  const promptId = useId()
  const hiddenTests = hasHiddenTests ? "Has hidden tests" : "No hidden tests"

  function toggle(event: MouseEvent<HTMLTableRowElement>) {
    const isOnButton = (event.target as Element).closest("button") !== null
    // A drag that selects text in the row ends in a click too.
    const hasSelection = !!window.getSelection()?.toString()
    if (hasSelection && !isOnButton) return
    setIsOpen(!isOpen)
  }

  return (
    <Fragment>
      {/* The button has no handler of its own: its click, by key too, bubbles to the row. */}
      <tr
        {...pickable(`task:${name}`, () =>
          countPick("task", name, { warning: rates?.of?.get(name)?.warning })
        )}
        onClick={toggle}
        className="cursor-pointer border-t border-line hover:bg-raised"
      >
        <th
          scope="row"
          className="py-3 pr-4 font-mono font-normal wrap-anywhere"
        >
          {name}
          {rates?.marksHiddenTests && hasHiddenTests && (
            <span
              role="img"
              title={hiddenTests}
              aria-label={hiddenTests}
              className="ml-2 inline-flex align-middle text-muted"
            >
              <Lock aria-hidden className="size-4" />
            </span>
          )}
          {waiting && (
            <span
              role="img"
              title={waiting}
              aria-label={waiting}
              className="ml-2 inline-flex align-middle text-undecided"
            >
              <UserRoundCheck aria-hidden className="size-4" />
            </span>
          )}
        </th>
        <td className="py-3 pr-4">
          <span className="flex flex-wrap gap-2">
            {tags.map((tag) => (
              <Tag key={tag}>{tag}</Tag>
            ))}
          </span>
        </td>
        <td className="py-3 pr-4">
          {rates ? (
            <PassRateCell rate={rates.of?.get(name)} />
          ) : (
            <span
              role="img"
              title={hiddenTests}
              aria-label={hiddenTests}
              className="inline-flex align-middle"
            >
              {hasHiddenTests ? (
                <Lock aria-hidden className="size-4" />
              ) : (
                <span className="text-muted">–</span>
              )}
            </span>
          )}
        </td>
        <td className="py-3">
          <SymbolButton
            size="small"
            label={
              knownRuns.length > 0
                ? `Prompt and known runs of ${name}`
                : `Prompt of ${name}`
            }
            aria-expanded={isOpen}
            aria-controls={isOpen ? promptId : undefined}
          >
            <ChevronRight className={cn(isOpen && "rotate-90")} />
          </SymbolButton>
        </td>
      </tr>
      {isOpen && (
        <tr id={promptId}>
          <td colSpan={4} className="pb-4">
            <p
              {...pickable(`prompt:${name}`, () => promptPick(name, prompt))}
              className={cn(
                // Keeps a long prompt out of the column widths, which would move on opening.
                "max-w-3xl leading-6 wrap-anywhere whitespace-pre-wrap [contain:inline-size]",
                rates && "max-w-none rounded-lg bg-raised p-4 font-mono text-xs"
              )}
            >
              {prompt}
            </p>
            {known && knownRuns.length > 0 && (
              // As the prompt, it must not widen the columns.
              <div className="mt-4 [contain:inline-size]">
                <KnownRunList
                  runs={knownRuns}
                  onConfirmed={known.onConfirmed}
                />
              </div>
            )}
          </td>
        </tr>
      )}
    </Fragment>
  )
}

function PassRateCell({ rate }: { rate: MarkedRate | undefined }) {
  const share = rate?.graded ? rate.passed / rate.graded : null
  return (
    <span className="flex items-center gap-2 font-mono text-xs whitespace-nowrap">
      <span className="w-28 min-w-12 shrink">
        <ShareBar share={share ?? 0} color="var(--color-muted)" size="md" />
      </span>
      <span className="w-9 text-right">
        {share === null ? "?" : formatPercent(share)}
      </span>
      {rate && (
        <span className="min-w-20 text-muted">
          {rate.passed} of {rate.graded}
        </span>
      )}
      {rate?.warning && (
        // The row opens on a click, and the popover's clicks bubble here too.
        <span onClick={(event) => event.stopPropagation()} className="flex">
          <TrustMark {...rate.warning} label="pass rate" />
        </span>
      )}
    </span>
  )
}
