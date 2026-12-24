import { Dialog } from "@base-ui/react/dialog"
import { X } from "lucide-react"

import { SymbolButton } from "@/components/sift/SymbolButton"
import type { TaskDefinition } from "@/lib/api"

import { TaskTable } from "./TaskTable"

// Base UI marks the popup while it enters and leaves, and waits for the transition to end.
const SLIDE =
  "transition-transform duration-250 ease-out data-[ending-style]:translate-x-full data-[starting-style]:translate-x-full motion-reduce:transition-none"
const FADE =
  "transition-opacity duration-250 data-[ending-style]:opacity-0 data-[starting-style]:opacity-0 motion-reduce:transition-none"

/** The eval's tasks, from the right edge and over the canvas. */
export function TasksDrawer({
  tasks,
  open,
  onOpenChange,
}: {
  tasks: TaskDefinition[]
  open: boolean
  onOpenChange: (open: boolean) => void
}) {
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Backdrop
          className={`fixed inset-0 z-40 bg-surface/60 ${FADE}`}
        />
        <Dialog.Popup
          className={`fixed inset-y-0 right-0 z-40 flex w-[640px] max-w-full [scrollbar-width:thin] flex-col overflow-y-auto border-l border-line bg-surface px-8 pb-10 text-text outline-none ${SLIDE}`}
        >
          <header className="sticky top-0 z-10 -mx-8 flex items-center gap-4 bg-surface px-8 pt-7 pb-6">
            <Dialog.Title className="flex-1 text-base">
              Tasks{" "}
              <span className="ml-2 font-mono text-muted">{tasks.length}</span>
            </Dialog.Title>
            <Dialog.Close
              render={<SymbolButton label="Close" children={<X />} />}
            />
          </header>
          <TaskTable tasks={tasks} />
        </Dialog.Popup>
      </Dialog.Portal>
    </Dialog.Root>
  )
}
