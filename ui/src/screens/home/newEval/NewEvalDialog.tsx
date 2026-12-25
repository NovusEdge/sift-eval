import { Dialog } from "@base-ui/react/dialog"
import { LoaderCircle, Terminal, X } from "lucide-react"
import { type FormEvent, type ReactNode, useRef, useState } from "react"

import { AgentLogo } from "@/components/sift/ModelName"
import opencodeMark from "@/components/sift/providers/opencode.svg?url"
import { SymbolButton } from "@/components/sift/SymbolButton"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import {
  createEval,
  type EvalEntry,
  type EvalTemplate,
  type NewEval,
} from "@/lib/api"
import { createFailure, initFiles, nameProblem } from "@/lib/data/newEval"
import { evalPath, navigate } from "@/lib/route"
import { cn } from "@/lib/utils"

import { FilesFolder } from "./FilesFolder"
import { FolderField } from "./FolderField"

const TEMPLATES: { id: EvalTemplate; label: string; line: string }[] = [
  { id: "coding-agent", label: "Coding agent", line: "Agent works on a repo" },
  {
    id: "python-agent",
    label: "Python agent",
    line: "Agent is your function",
  },
]

type Agent = NonNullable<NewEval["agent"]>

const AGENTS: { id: Agent; label: string }[] = [
  { id: "claude", label: "Claude Code" },
  { id: "codex", label: "Codex" },
  { id: "pi", label: "pi" },
  { id: "opencode", label: "opencode" },
]

type Props = {
  /** The served folders an eval can be created in. Empty only where `canAdd`. */
  folders: string[]
  canAdd: boolean
  evals: readonly EvalEntry[]
  onCreated: (entry: EvalEntry) => void
}

/**
 * The dialog that takes what `sift init` takes. The home holds whether it is open: its
 * button moves once a folder added here brings evals, and the form must not go with it.
 */
export function NewEvalDialog({
  isOpen,
  onOpenChange,
  folders,
  canAdd,
  evals,
  onCreated,
}: Props & { isOpen: boolean; onOpenChange: (isOpen: boolean) => void }) {
  const [isCreating, setCreating] = useState(false)
  const nameField = useRef<HTMLInputElement>(null)

  return (
    <Dialog.Root
      open={isOpen}
      // Held open while the server writes: its answer has nowhere else to go.
      onOpenChange={(open) => !isCreating && onOpenChange(open)}
    >
      <Dialog.Portal>
        <Dialog.Backdrop className="fixed inset-0 z-50 bg-scrim" />
        <Dialog.Popup
          initialFocus={nameField}
          className="fixed inset-0 z-50 m-auto flex h-fit max-h-[calc(100%-32px)] w-[880px] max-w-[calc(100%-32px)] flex-col gap-5 overflow-y-auto rounded-2xl border border-line bg-surface px-8 py-6 text-sm text-text outline-none"
        >
          <header className="flex items-center gap-4">
            <Dialog.Title className="flex-1 text-2xl font-medium tracking-tight">
              New eval
            </Dialog.Title>
            <Dialog.Close
              render={<SymbolButton label="Close" children={<X />} />}
            />
          </header>
          {/* Mounted with the dialog, so each opening starts empty. */}
          <NewEvalForm
            folders={folders}
            canAdd={canAdd}
            evals={evals}
            nameField={nameField}
            isCreating={isCreating}
            onCreatingChange={setCreating}
            onCreated={(entry) => {
              onCreated(entry)
              navigate(evalPath(entry.name ?? ""), { leavesEval: true })
            }}
          />
        </Dialog.Popup>
      </Dialog.Portal>
    </Dialog.Root>
  )
}

function NewEvalForm({
  folders,
  canAdd,
  evals,
  nameField,
  isCreating,
  onCreatingChange,
  onCreated,
}: Props & {
  nameField: React.RefObject<HTMLInputElement | null>
  isCreating: boolean
  onCreatingChange: (isCreating: boolean) => void
}) {
  const [name, setName] = useState("")
  const [template, setTemplate] = useState<EvalTemplate>("coding-agent")
  const [agent, setAgent] = useState<Agent>("claude")
  const [folder, setFolder] = useState<string | undefined>(folders[0])
  const [wantsPath, setWantsPath] = useState(false)
  // While a path is being typed, the folder chosen before is not what the person means.
  const isTypingPath = canAdd && (wantsPath || folder === undefined)
  const [refusal, setRefusal] = useState<ReturnType<
    typeof createFailure
  > | null>(null)

  const problem =
    nameProblem(name, evals) ??
    (refusal?.field === "name" ? refusal.text : null)

  async function create(event: FormEvent) {
    event.preventDefault()
    if (name === "" || problem || isCreating) return
    if (folder === undefined || isTypingPath) return
    onCreatingChange(true)
    setRefusal(null)
    try {
      const entry = await createEval({
        name,
        template,
        folder,
        ...(template === "coding-agent" && { agent }),
      })
      onCreated(entry)
    } catch (error) {
      setRefusal(createFailure(error))
    }
    onCreatingChange(false)
  }

  return (
    <form onSubmit={create} className="flex flex-col gap-5">
      <div className="grid gap-8 min-[900px]:grid-cols-2">
        <fieldset
          disabled={isCreating}
          className={cn(
            "flex min-w-0 flex-col gap-5",
            isCreating && "opacity-60"
          )}
        >
          <Field label="Name">
            <Input
              ref={nameField}
              aria-label="Name"
              aria-invalid={problem ? true : undefined}
              autoComplete="off"
              spellCheck={false}
              value={name}
              onChange={(event) => {
                setName(event.target.value)
                setRefusal(null)
              }}
              className="h-9 font-mono"
            />
            <p role="alert" className="text-fail empty:hidden">
              {problem}
            </p>
          </Field>

          <Field label="Template">
            <div className="grid grid-cols-2 gap-2">
              {TEMPLATES.map((option) => (
                <Choice
                  key={option.id}
                  group="template"
                  isChecked={template === option.id}
                  onPick={() => setTemplate(option.id)}
                >
                  <span className="block font-medium">{option.label}</span>
                  <span className="block text-xs text-muted">
                    {option.line}
                  </span>
                </Choice>
              ))}
            </div>
          </Field>

          {/* The server refuses an agent with the python template, as `sift init` does. */}
          {template === "coding-agent" && (
            <Field label="Agent">
              <div className="grid grid-cols-4 gap-2">
                {AGENTS.map((option) => (
                  <Choice
                    key={option.id}
                    group="agent"
                    isChecked={agent === option.id}
                    onPick={() => setAgent(option.id)}
                    className="flex flex-col items-center gap-2 px-1 py-3 whitespace-nowrap"
                  >
                    <AgentMark id={option.id} />
                    <span className="text-xs">{option.label}</span>
                  </Choice>
                ))}
              </div>
            </Field>
          )}

          <Field label="Folder">
            <FolderField
              offered={folders}
              canAdd={canAdd}
              sample={folders[0] ?? evals[0]?.path}
              name={name}
              folder={folder}
              wantsPath={wantsPath}
              onWantsPathChange={setWantsPath}
              onChoose={(path) => {
                setFolder(path)
                setRefusal(null)
              }}
            />
          </Field>
        </fieldset>
        <div className="flex items-center justify-center">
          <FilesFolder name={name || "?"} files={initFiles(template, agent)} />
        </div>
      </div>

      {refusal?.field === "form" && (
        <div role="alert" className="rounded-lg border border-fail px-3 py-2">
          <p className="text-fail">Could not create</p>
          <p className="font-mono text-xs leading-5 break-all text-muted">
            {refusal.text}
          </p>
        </div>
      )}

      <footer className="flex justify-end gap-2">
        <Dialog.Close
          render={<Button variant="outline" size="lg" />}
          disabled={isCreating}
        >
          Cancel
        </Dialog.Close>
        <Button
          type="submit"
          size="lg"
          disabled={name === "" || !!problem || isCreating || isTypingPath}
        >
          {isCreating && <LoaderCircle aria-hidden className="animate-spin" />}
          {isCreating ? "Creating" : "Create"}
        </Button>
      </footer>
    </form>
  )
}

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <fieldset className="flex min-w-0 flex-col gap-2">
      <legend className="mb-2 text-muted">{label}</legend>
      {children}
    </fieldset>
  )
}

/** A radio drawn as a tile; the input stays for the keyboard. */
function Choice({
  group,
  isChecked,
  onPick,
  className,
  children,
}: {
  group: string
  isChecked: boolean
  onPick: () => void
  className?: string
  children: ReactNode
}) {
  return (
    <label
      className={cn(
        "cursor-pointer rounded-lg border px-3 py-2 outline-ring has-[:focus-visible]:outline-2",
        isChecked ? "border-accent bg-raised" : "border-line",
        className
      )}
    >
      <input
        type="radio"
        name={group}
        checked={isChecked}
        onChange={onPick}
        className="sr-only"
      />
      {children}
    </label>
  )
}

function AgentMark({ id }: { id: Agent }) {
  // opencode's mark is filed as a host's, not a program's, so it is named here.
  if (id === "opencode") {
    return (
      <span
        aria-hidden
        style={{ maskImage: `url("${opencodeMark}")` }}
        className="size-5 bg-current mask-contain mask-center mask-no-repeat"
      />
    )
  }
  return (
    // A flex box, or a mark drawn as a mask is an inline span and has no size.
    <span aria-hidden className="flex">
      <AgentLogo
        program={id}
        className="size-5"
        fallback={<Terminal className="size-5" />}
      />
    </span>
  )
}
