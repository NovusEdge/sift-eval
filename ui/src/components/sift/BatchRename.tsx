import { Pencil } from "lucide-react"
import {
  type FocusEvent,
  type KeyboardEvent,
  type ReactNode,
  useEffect,
  useRef,
  useState,
} from "react"

import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { renameBatch } from "@/lib/api"
import { refetchEverything } from "@/lib/useApi"

import { shortBatchId } from "./format"

/** What shows the batch, with a control that turns it into a text field for its name. */
export function BatchRename({
  batchId,
  name = "",
  children,
}: {
  batchId: string
  name?: string
  children: ReactNode
}) {
  const [draft, setDraft] = useState<string | null>(null)
  const [refusal, setRefusal] = useState<string | null>(null)
  const buttonRef = useRef<HTMLButtonElement>(null)
  const isEditing = draft !== null
  // The button is not there while the field is, so focus goes back once it is drawn again.
  const wasEditing = useRef(false)
  useEffect(() => {
    if (wasEditing.current && !isEditing) buttonRef.current?.focus()
    wasEditing.current = isEditing
  }, [isEditing])

  const close = () => {
    setDraft(null)
    setRefusal(null)
  }

  const save = async (text: string) => {
    if (text.trim() === name) return close()
    try {
      await renameBatch(batchId, text)
    } catch (error) {
      setRefusal((error as Error).message)
      return
    }
    refetchEverything()
    close()
  }

  const onKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === "Tab") return
    // The picker and the trial screen have keys of their own.
    event.stopPropagation()
    if (event.nativeEvent.isComposing) return
    if (event.key === "Enter") {
      event.preventDefault()
      void save(event.currentTarget.value)
    }
    if (event.key === "Escape") {
      event.preventDefault()
      close()
    }
  }

  // The picker's popup sends focus that lands in its list to the search box, and its list
  // takes Enter for the highlighted batch. Neither may reach it from these controls.
  const keepFocus = (event: FocusEvent) => event.stopPropagation()

  if (!isEditing) {
    return (
      <span
        className="flex min-w-0 items-center gap-1"
        onFocus={keepFocus}
        onKeyDown={(event) => {
          if (event.key === "Enter" || event.key === " ")
            event.stopPropagation()
        }}
      >
        {children}
        <Button
          ref={buttonRef}
          variant="ghost"
          size="icon-xs"
          title="Rename"
          aria-label={`Rename batch ${name || shortBatchId(batchId)}`}
          className="shrink-0 text-muted"
          onClick={() => setDraft(name)}
        >
          <Pencil aria-hidden />
        </Button>
      </span>
    )
  }
  return (
    <span
      className="flex w-full min-w-0 flex-col gap-1 p-0.5"
      onFocus={keepFocus}
    >
      <Input
        autoFocus
        aria-label="Batch name"
        aria-invalid={refusal !== null}
        value={draft}
        onFocus={(event) => event.currentTarget.select()}
        onChange={(event) => setDraft(event.target.value)}
        onKeyDown={onKeyDown}
        className="h-7 font-mono text-sm"
      />
      {refusal && (
        <span role="alert" className="font-sans text-xs text-fail">
          {refusal}
        </span>
      )}
    </span>
  )
}
