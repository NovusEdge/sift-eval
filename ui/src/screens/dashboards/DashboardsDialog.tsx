import { Check, Pencil, RotateCcw, Trash2 } from "lucide-react"
import { type RefObject, useId, useRef, useState } from "react"
import { flushSync } from "react-dom"

import { GrowingDialog } from "@/components/sift/GrowingDialog"
import { SymbolButton } from "@/components/sift/SymbolButton"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { cn } from "@/lib/utils"

import { coverageText } from "./dashboardList"
import { NewDashboardForm } from "./NewDashboardForm"
import type { Dashboard, Dashboards } from "./savedDashboards"
import { coveredConfigs, NO_SCOPE, shownTiles } from "./scope"
import type { TemplateChoice } from "./templates"

/** The button at the top of the screen, and the dialog of dashboards it opens. */
export function DashboardsDialog({
  open,
  onOpenChange,
  saved: { selectedId, dashboards },
  configs,
  onSelect,
  onCreate,
  onRename,
  onReset,
  onDelete,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  saved: Dashboards
  /** Every config of the eval. */
  configs: string[]
  onSelect: (id: string) => void
  onCreate: (choice: TemplateChoice, name: string) => void
  onRename: (id: string, name: string) => void
  /** Of the open dashboard. */
  onReset: () => void
  onDelete: (id: string) => void
}) {
  const headingId = useId()
  const triggerRef = useRef<HTMLButtonElement>(null)
  const openRowRef = useRef<HTMLButtonElement>(null)
  const selected = dashboards.find(({ id }) => id === selectedId)!
  const purpose = `Dashboards: ${selected.name}, open the list`

  function closeAfter(act: () => void) {
    onOpenChange(false)
    act()
  }
  function remove(id: string) {
    // The row that asked is gone with its dashboard, so focus needs the next render.
    flushSync(() => onDelete(id))
    openRowRef.current?.focus()
  }

  return (
    <>
      <Button
        ref={triggerRef}
        variant="outline"
        size="sm"
        aria-haspopup="dialog"
        aria-label={purpose}
        title={purpose}
        onClick={() => onOpenChange(true)}
      >
        Dashboards
      </Button>
      <GrowingDialog
        open={open}
        onOpenChange={onOpenChange}
        originRef={triggerRef}
        initialFocus={openRowRef}
        title="Dashboards"
        fitsContent
      >
        <div className="grid min-h-0 grid-cols-[minmax(0,2fr)_minmax(0,3fr)] items-start gap-8 overflow-y-auto p-1 max-[60rem]:grid-cols-1">
          <section aria-labelledby={headingId} className="flex flex-col gap-4">
            <h3 id={headingId} className="text-base font-medium">
              Your dashboards
            </h3>
            <ul className="flex flex-col gap-1">
              {dashboards.map((dashboard) => {
                const { id } = dashboard
                const isOpen = id === selectedId
                return (
                  <DashboardRow
                    key={id}
                    dashboard={dashboard}
                    configs={configs}
                    openRef={isOpen ? openRowRef : undefined}
                    onSelect={() => closeAfter(() => onSelect(id))}
                    onRename={(name) => onRename(id, name)}
                    onReset={isOpen ? () => closeAfter(onReset) : undefined}
                    onDelete={
                      id !== "default" && dashboards.length > 1
                        ? () => remove(id)
                        : undefined
                    }
                  />
                )
              })}
            </ul>
          </section>
          <NewDashboardForm
            configs={configs}
            count={dashboards.length}
            onCreate={(choice, name) =>
              closeAfter(() => onCreate(choice, name))
            }
          />
        </div>
      </GrowingDialog>
    </>
  )
}

function DashboardRow({
  dashboard,
  configs,
  openRef,
  onSelect,
  onRename,
  onReset,
  onDelete,
}: {
  dashboard: Dashboard
  configs: string[]
  /** Given to the row of the open dashboard only. */
  openRef?: RefObject<HTMLButtonElement | null>
  onSelect: () => void
  onRename: (name: string) => void
  onReset?: () => void
  onDelete?: () => void
}) {
  const [asking, setAsking] = useState<"rename" | "delete" | null>(null)
  // The button that asked, which gets the focus back.
  const [asked, setAsked] = useState<"rename" | "delete" | null>(null)
  const { name, scope } = dashboard
  const covered = coveredConfigs(scope ?? NO_SCOPE, configs)
  const tileCount = shownTiles(dashboard, covered).length
  const tiles = tileCount === 1 ? "1 tile" : `${tileCount} tiles`
  const isOpen = openRef !== undefined

  function ask(what: "rename" | "delete") {
    setAsked(what)
    setAsking(what)
  }
  /** Escape ends the question here, before the dialog takes it as its own. */
  function cancelOnEscape(event: React.KeyboardEvent) {
    if (event.key !== "Escape") return
    event.preventDefault()
    event.stopPropagation()
    setAsking(null)
  }

  if (asking === "rename") {
    return (
      <li className="rounded-lg border border-line px-3 py-2">
        <form
          onKeyDown={cancelOnEscape}
          onSubmit={(event) => {
            event.preventDefault()
            const field = new FormData(event.currentTarget).get("name")
            const next = String(field).trim()
            if (next && next !== name) onRename(next)
            setAsking(null)
          }}
        >
          <Input
            name="name"
            aria-label={`New name for ${name}`}
            defaultValue={name}
            maxLength={60}
            autoComplete="off"
            autoFocus
            onFocus={({ target }) => target.select()}
          />
        </form>
      </li>
    )
  }
  if (asking === "delete") {
    return (
      <li
        onKeyDown={cancelOnEscape}
        className="flex flex-wrap items-center gap-2 rounded-lg border border-line px-3 py-2"
      >
        <span className="min-w-0 flex-1 wrap-anywhere">Delete '{name}'?</span>
        <Button variant="destructive" size="sm" onClick={onDelete}>
          Delete
        </Button>
        <Button
          variant="outline"
          size="sm"
          autoFocus
          onClick={() => setAsking(null)}
        >
          Cancel
        </Button>
      </li>
    )
  }
  return (
    <li
      className={cn(
        "flex items-center gap-1 rounded-lg border border-transparent pr-2 hover:bg-raised",
        isOpen && "border-line bg-raised"
      )}
    >
      <button
        ref={openRef}
        type="button"
        aria-current={isOpen}
        onClick={onSelect}
        className="flex min-w-0 flex-1 cursor-pointer items-center gap-2 rounded-lg px-2 py-2 text-left outline-ring focus-visible:outline-2"
      >
        <Check
          aria-hidden
          className={cn("size-4 shrink-0 text-accent", !isOpen && "invisible")}
        />
        <span className="flex min-w-0 flex-col">
          <span className="truncate font-medium">{name}</span>
          <span className="text-muted">
            {coverageText(scope, configs)} · {tiles}
          </span>
        </span>
      </button>
      {onReset && (
        <SymbolButton
          size="small"
          label={`Reset ${name} to default tiles`}
          onClick={onReset}
          children={<RotateCcw />}
        />
      )}
      <SymbolButton
        size="small"
        label={`Rename ${name}`}
        autoFocus={asked === "rename"}
        onClick={() => ask("rename")}
        children={<Pencil />}
      />
      {onDelete && (
        <SymbolButton
          size="small"
          label={`Delete ${name}`}
          autoFocus={asked === "delete"}
          onClick={() => ask("delete")}
          children={<Trash2 />}
        />
      )}
    </li>
  )
}
