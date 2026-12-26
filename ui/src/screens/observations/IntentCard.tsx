import { useEffect, useId, useRef, useState } from "react"

import { Button } from "@/components/ui/button"
import { type EvalDefinition, fetchDefinition } from "@/lib/api"
import { useApi } from "@/lib/useApi"
import { cn } from "@/lib/utils"
import { useEvalData } from "@/shell/evalData"

/** What intent.md says a good result is. The text changes through proposals, not here. */
export function IntentCard() {
  const evalName = useEvalData().summary.data?.suite
  const definition = useApi(
    async () => (evalName ? fetchDefinition(evalName) : null),
    [evalName],
    { refetchOnFocus: true }
  )
  if (!definition.data) return null
  return <IntentView intent={definition.data.intent} />
}

export function IntentView({
  intent: { shared, tasks },
}: {
  intent: EvalDefinition["intent"]
}) {
  const [isOpen, setIsOpen] = useState(false)
  const [isCut, setIsCut] = useState(false)
  const textRef = useRef<HTMLParagraphElement>(null)
  const bodyId = useId()
  const headingId = useId()

  // Whether three lines hide anything depends on the width.
  useEffect(() => {
    const element = textRef.current
    if (!element || isOpen) return
    const observer = new ResizeObserver(() =>
      setIsCut(element.scrollHeight > element.clientHeight)
    )
    observer.observe(element)
    return () => observer.disconnect()
  }, [isOpen, shared])

  const taskCount = `${tasks.length} task ${tasks.length === 1 ? "note" : "notes"}`
  const isEmpty = !shared && tasks.length === 0

  return (
    <section
      aria-labelledby={headingId}
      className="flex shrink-0 flex-col items-start gap-2 rounded-xl border border-line bg-surface p-4 text-sm"
    >
      <h2 id={headingId} className="text-base font-medium">
        What a good result is
      </h2>
      {isEmpty ? (
        <p className="text-muted">This eval has no intent.md yet.</p>
      ) : (
        <div id={bodyId} className="flex w-full max-w-3xl flex-col gap-3">
          {shared && (
            <p
              ref={textRef}
              className={cn(
                "leading-6 wrap-anywhere whitespace-pre-wrap",
                !isOpen && "line-clamp-3"
              )}
            >
              {shared}
            </p>
          )}
          {isOpen && tasks.length > 0 && (
            <dl className="flex flex-col gap-3">
              {tasks.map(({ task, text }) => (
                <div key={task}>
                  <dt className="font-mono wrap-anywhere text-muted">{task}</dt>
                  <dd className="leading-6 wrap-anywhere whitespace-pre-wrap">
                    {text}
                  </dd>
                </div>
              ))}
            </dl>
          )}
        </div>
      )}
      {(tasks.length > 0 || isCut) && (
        <Button
          variant="ghost"
          size="sm"
          className="-ml-2"
          aria-expanded={isOpen}
          aria-controls={bodyId}
          onClick={() => setIsOpen(!isOpen)}
        >
          {isOpen && "Show less"}
          {!isOpen &&
            (tasks.length ? `Show all, with ${taskCount}` : "Show all")}
        </Button>
      )}
    </section>
  )
}
