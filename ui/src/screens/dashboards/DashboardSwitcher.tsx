import { Popover } from "@base-ui/react/popover"
import { Check, ChevronDown } from "lucide-react"
import { useId, useState } from "react"

import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { cn } from "@/lib/utils"

import { NewDashboardForm } from "./NewDashboardForm"
import type { Dashboards } from "./savedDashboards"
import type { TemplateChoice } from "./templates"

const PURPOSE = "Switch, rename or reset dashboards"

/** The saved dashboards, and what can be done to the selected one. */
export function DashboardSwitcher({
  saved: { selectedId, dashboards },
  configs,
  onSelect,
  onCreate,
  onRename,
  onReset,
  onDelete,
}: {
  saved: Dashboards
  /** Every config of the eval, for the templates that ask for one. */
  configs: string[]
  onSelect: (id: string) => void
  onCreate: (choice: TemplateChoice) => void
  onRename: (name: string) => void
  onReset: () => void
  onDelete: () => void
}) {
  const nameId = useId()
  const [isOpen, setIsOpen] = useState(false)
  const [isCreating, setIsCreating] = useState(false)
  const selected = dashboards.find(({ id }) => id === selectedId)!

  function rename(input: HTMLInputElement) {
    const name = input.value.trim() || selected.name
    input.value = name
    if (name !== selected.name) onRename(name)
  }

  return (
    <Popover.Root
      open={isOpen}
      onOpenChange={(open) => {
        setIsOpen(open)
        if (open) setIsCreating(false)
      }}
    >
      <Popover.Trigger
        title={PURPOSE}
        render={<Button variant="outline" size="sm" />}
      >
        Dashboards
        <ChevronDown aria-hidden />
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Positioner sideOffset={8} align="end" className="z-50">
          <Popover.Popup
            aria-label={PURPOSE}
            className="flex w-72 flex-col gap-4 rounded-sm border border-line bg-raised p-4 text-sm text-text outline-none"
          >
            {isCreating ? (
              <NewDashboardForm
                configs={configs}
                onCreate={(choice) => {
                  onCreate(choice)
                  setIsOpen(false)
                }}
                onCancel={() => setIsCreating(false)}
              />
            ) : (
              <>
                <ul className="-mx-2 flex max-h-60 flex-col overflow-y-auto">
                  {dashboards.map(({ id, name }) => (
                    <li key={id}>
                      <button
                        type="button"
                        aria-current={id === selectedId}
                        onClick={() => onSelect(id)}
                        className="flex w-full cursor-pointer items-center gap-2 rounded-sm px-2 py-1.5 text-left outline-ring hover:bg-line focus-visible:outline-2"
                      >
                        <Check
                          aria-hidden
                          className={cn(
                            "size-4 shrink-0 text-accent",
                            id !== selectedId && "invisible"
                          )}
                        />
                        <span className="truncate">{name}</span>
                      </button>
                    </li>
                  ))}
                </ul>
                <div className="flex flex-col gap-2 border-t border-line pt-4">
                  <label htmlFor={nameId} className="text-muted">
                    Name
                  </label>
                  <Input
                    id={nameId}
                    // Remounted for another dashboard, since the field holds its own text.
                    key={selectedId}
                    defaultValue={selected.name}
                    maxLength={60}
                    autoComplete="off"
                    onBlur={({ target }) => rename(target)}
                    onKeyDown={({ key, currentTarget }) => {
                      if (key === "Enter") rename(currentTarget)
                    }}
                  />
                </div>
                <div className="flex flex-wrap gap-2 border-t border-line pt-4">
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => setIsCreating(true)}
                  >
                    New dashboard
                  </Button>
                  <Button variant="outline" size="sm" onClick={onReset}>
                    Reset to default tiles
                  </Button>
                  {dashboards.length > 1 && (
                    <Button variant="outline" size="sm" onClick={onDelete}>
                      Delete this dashboard
                    </Button>
                  )}
                </div>
              </>
            )}
          </Popover.Popup>
        </Popover.Positioner>
      </Popover.Portal>
    </Popover.Root>
  )
}
