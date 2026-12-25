import { type KeyboardEvent, useState } from "react"

import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { addFolder } from "@/lib/api"
import { folderField, pathPlaceholder, separatorOf } from "@/lib/data/newEval"
import { refetchEverything } from "@/lib/useApi"

// No path is empty, so no folder has this value.
const ANOTHER = ""

/** Where the eval goes: an offered folder, or one typed here for the server to add. */
export function FolderField({
  offered,
  canAdd,
  sample,
  name,
  folder,
  wantsPath,
  onWantsPathChange,
  onChoose,
}: {
  offered: string[]
  canAdd: boolean
  /** A path the server gave, whose shape the input shows. */
  sample: string | undefined
  name: string
  folder: string | undefined
  wantsPath: boolean
  onWantsPathChange: (wantsPath: boolean) => void
  onChoose: (folder: string) => void
}) {
  const field = folderField(offered, folder, { canAdd, wantsPath })
  // Focus goes back to the list only after the input was open, not as the dialog opens.
  const [hasTyped, setHasTyped] = useState(false)

  function close() {
    setHasTyped(true)
    onWantsPathChange(false)
  }

  if (field.kind === "path") {
    return (
      <PathInput
        placeholder={pathPlaceholder(sample)}
        // Not on a dialog that opens here: the name comes first.
        takesFocus={field.canCancel}
        onCancel={field.canCancel ? close : null}
        onAdded={(added) => {
          onChoose(added)
          close()
        }}
      />
    )
  }

  return (
    <>
      {field.kind === "select" && (
        <select
          aria-label="Folder"
          autoFocus={hasTyped}
          value={folder}
          onChange={(event) => {
            if (event.target.value === ANOTHER) onWantsPathChange(true)
            else onChoose(event.target.value)
          }}
          className="h-9 rounded-lg border border-line bg-surface px-2 font-mono text-xs outline-ring focus-visible:outline-2"
        >
          {field.options.map((path) => (
            <option key={path}>{path}</option>
          ))}
          {field.canAdd && <option value={ANOTHER}>Another folder…</option>}
        </select>
      )}
      <div className="flex items-start gap-3">
        <p className="min-w-0 flex-1 font-mono text-xs leading-5 break-all text-muted">
          {folder}
          {folder && separatorOf(folder)}
          <span className="text-text">{name || "?"}</span>
        </p>
        {field.kind === "single" && field.canAdd && (
          <Button
            type="button"
            variant="ghost"
            size="sm"
            autoFocus={hasTyped}
            onClick={() => onWantsPathChange(true)}
            className="text-muted"
          >
            Another folder…
          </Button>
        )}
      </div>
    </>
  )
}

function PathInput({
  placeholder,
  takesFocus,
  onCancel,
  onAdded,
}: {
  placeholder: string
  takesFocus: boolean
  /** Null when there is no list to go back to. */
  onCancel: (() => void) | null
  onAdded: (folder: string) => void
}) {
  const [path, setPath] = useState("")
  const [refusal, setRefusal] = useState<string | null>(null)
  const [isAdding, setAdding] = useState(false)

  async function add() {
    if (path === "" || isAdding) return
    setAdding(true)
    try {
      const { folder } = await addFolder(path)
      refetchEverything()
      onAdded(folder)
    } catch (error) {
      setRefusal((error as Error).message)
    }
    setAdding(false)
  }

  function onKeyDown(event: KeyboardEvent) {
    if (event.key === "Enter") {
      // Or the form around it creates the eval.
      event.preventDefault()
      void add()
    } else if (event.key === "Escape" && onCancel) {
      // Or the dialog around it closes.
      event.preventDefault()
      event.stopPropagation()
      onCancel()
    }
  }

  return (
    <>
      <div className="flex gap-2">
        <Input
          aria-label="Folder path"
          aria-invalid={refusal ? true : undefined}
          autoFocus={takesFocus}
          autoComplete="off"
          spellCheck={false}
          placeholder={placeholder}
          value={path}
          onChange={(event) => {
            setPath(event.target.value)
            setRefusal(null)
          }}
          onKeyDown={onKeyDown}
          className="h-9 min-w-0 flex-1 font-mono text-xs md:text-xs"
        />
        <Button
          type="button"
          variant="outline"
          size="lg"
          disabled={path === "" || isAdding}
          onClick={add}
        >
          Add
        </Button>
        {onCancel && (
          <Button type="button" variant="ghost" size="lg" onClick={onCancel}>
            Cancel
          </Button>
        )}
      </div>
      <p role="alert" className="break-all text-fail empty:hidden">
        {refusal}
      </p>
    </>
  )
}
