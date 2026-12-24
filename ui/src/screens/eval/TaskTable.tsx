import { ChevronRight, Lock } from "lucide-react"
import { Fragment, type MouseEvent, useId, useState } from "react"

import { SymbolButton } from "@/components/sift/SymbolButton"
import { Tag } from "@/components/sift/Tag"
import type { TaskDefinition } from "@/lib/api"
import { cn } from "@/lib/utils"

export function TaskTable({ tasks }: { tasks: TaskDefinition[] }) {
  return (
    <section
      aria-label="Tasks"
      className="rounded-sm border border-line px-6 text-sm"
    >
      {tasks.length > 0 ? (
        <table aria-label="Tasks" className="w-full text-left">
          <thead className="text-muted">
            <tr>
              <th className="w-3/10 py-3 pr-4 font-normal">
                Tasks <span className="ml-2 font-mono">{tasks.length}</span>
              </th>
              <th className="py-3 pr-4 font-normal">Tags</th>
              <th className="w-32 py-3 pr-4 font-normal">Hidden tests</th>
              <th className="w-6 py-3">
                <span className="sr-only">Prompt</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {tasks.map((task) => (
              <TaskRows key={task.name} task={task} />
            ))}
          </tbody>
        </table>
      ) : (
        <p className="py-4 text-muted">This eval defines no tasks.</p>
      )}
    </section>
  )
}

function TaskRows({
  task: { name, prompt, tags, has_hidden_tests: hasHiddenTests },
}: {
  task: TaskDefinition
}) {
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
        onClick={toggle}
        className="cursor-pointer border-t border-line hover:bg-raised"
      >
        <th
          scope="row"
          className="py-3 pr-4 font-mono font-normal wrap-anywhere"
        >
          {name}
        </th>
        <td className="py-3 pr-4">
          <span className="flex flex-wrap gap-2">
            {tags.map((tag) => (
              <Tag key={tag}>{tag}</Tag>
            ))}
          </span>
        </td>
        <td className="py-3 pr-4">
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
        </td>
        <td className="py-3">
          <SymbolButton
            size="small"
            label={`Prompt of ${name}`}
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
            <p className="max-w-3xl leading-6 wrap-anywhere whitespace-pre-wrap">
              {prompt}
            </p>
          </td>
        </tr>
      )}
    </Fragment>
  )
}
