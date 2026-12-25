import { type KeyboardEvent, useId, useRef, useState } from "react"
import { flushSync } from "react-dom"

import { GrowingDialog } from "@/components/sift/GrowingDialog"
import { ConfigLogo } from "@/components/sift/ModelName"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { cn } from "@/lib/utils"

import { coverageText } from "./dashboardList"
import { nextCell } from "./gridKeys"
import {
  coveredConfigs,
  NO_SCOPE,
  type Scope,
  scopeNote,
  toggle,
} from "./scope"

/** The button that says which configs a dashboard covers, and the dialog that changes them. */
export function ScopeControl({
  scope,
  configs,
  onChange,
}: {
  scope: Scope
  /** Every config of the eval. */
  configs: string[]
  onChange: (scope: Scope) => void
}) {
  const [isOpen, setIsOpen] = useState(false)
  const triggerRef = useRef<HTMLButtonElement>(null)
  const matchRef = useRef<HTMLInputElement>(null)
  const coverage = coverageText(scope, configs)

  return (
    <>
      <Button
        ref={triggerRef}
        variant="outline"
        size="sm"
        aria-haspopup="dialog"
        aria-label={`Configs on this dashboard: ${coverage}`}
        title={coverage}
        onClick={() => setIsOpen(true)}
        className="max-w-md"
      >
        <span className="truncate">{coverage}</span>
      </Button>
      <GrowingDialog
        open={isOpen}
        onOpenChange={setIsOpen}
        originRef={triggerRef}
        initialFocus={matchRef}
        title="Configs on this dashboard"
        fitsContent
      >
        <ScopeEditor
          scope={scope}
          configs={configs}
          onChange={onChange}
          matchRef={matchRef}
        />
      </GrowingDialog>
    </>
  )
}

function ScopeEditor({
  scope,
  configs,
  onChange,
  matchRef,
}: {
  scope: Scope
  configs: string[]
  onChange: (scope: Scope) => void
  matchRef: React.RefObject<HTMLInputElement | null>
}) {
  const id = useId()
  const [search, setSearch] = useState("")
  // The one cell that Tab reaches; the arrow keys move from there.
  const [activeCell, setActiveCell] = useState<string | null>(null)
  const groupsRef = useRef<HTMLDivElement>(null)
  const covered = coveredConfigs(scope, configs)
  const found = configs.filter((config) =>
    config.toLowerCase().includes(search.trim().toLowerCase())
  )
  const groups = [
    {
      title: "On this dashboard",
      cells: found.filter((config) => covered.includes(config)),
    },
    {
      title: "Not on it",
      cells: found.filter((config) => !covered.includes(config)),
    },
  ].filter(({ cells }) => cells.length > 0)
  const shown = groups.flatMap(({ cells }) => cells)
  const tabStop = shown.find((config) => config === activeCell) ?? shown[0]

  const cellOf = (config: string) =>
    groupsRef.current?.querySelector<HTMLElement>(
      `[data-config="${CSS.escape(config)}"]`
    )
  function move(config: string) {
    // The cell is drawn anew in the other group, so focus needs the next render.
    flushSync(() => {
      setActiveCell(config)
      onChange(toggle(scope, config, configs))
    })
    cellOf(config)?.focus()
  }
  function moveFocus(event: KeyboardEvent<HTMLDivElement>) {
    const cells = [
      ...event.currentTarget.querySelectorAll<HTMLElement>("[data-config]"),
    ]
    const from = cells.indexOf(event.target as HTMLElement)
    const to = nextCell(
      cells.map(({ offsetLeft, offsetTop }) => ({ offsetLeft, offsetTop })),
      from,
      event.key
    )
    if (to === null) return
    event.preventDefault()
    cells[to].focus()
  }

  return (
    <>
      <div className="flex flex-wrap items-center gap-3">
        <label htmlFor={`${id}-match`} className="text-muted">
          Configs containing
        </label>
        <Input
          ref={matchRef}
          id={`${id}-match`}
          value={scope.match}
          onChange={({ target }) => onChange({ ...scope, match: target.value })}
          autoComplete="off"
          spellCheck={false}
          className="w-56 font-mono"
        />
        <span role="status" className="text-muted">
          {covered.length} of {configs.length} configs
        </span>
      </div>
      <div className="flex flex-wrap items-center gap-3">
        <Input
          type="search"
          aria-label="Find config"
          placeholder="Find config"
          value={search}
          onChange={({ target }) => setSearch(target.value)}
          autoComplete="off"
          spellCheck={false}
          className="w-56"
        />
        <Button variant="outline" onClick={() => onChange(NO_SCOPE)}>
          Show every config
        </Button>
      </div>
      <div
        ref={groupsRef}
        onKeyDown={moveFocus}
        // Positioned, so that the cells' offsets are all measured from here.
        className="relative flex min-h-0 flex-col gap-5 overflow-y-auto p-1"
      >
        {groups.length === 0 && <p className="text-muted">No match</p>}
        {groups.map(({ title, cells }) => (
          <section
            key={title}
            aria-labelledby={`${id}-${title}`}
            className="flex flex-col gap-2"
          >
            <h3 id={`${id}-${title}`} className="text-base font-medium">
              {title}
            </h3>
            <ul className="grid grid-cols-4 gap-2 max-[60rem]:grid-cols-3 max-[40rem]:grid-cols-2">
              {cells.map((config) => {
                const note = scopeNote(scope, config, configs)
                const isOn = covered.includes(config)
                return (
                  <li key={config} className="flex min-w-0">
                    <button
                      type="button"
                      data-config={config}
                      aria-pressed={isOn}
                      tabIndex={config === tabStop ? 0 : -1}
                      onFocus={() => setActiveCell(config)}
                      onClick={() => move(config)}
                      title={config}
                      className={cn(
                        "flex w-full min-w-0 cursor-pointer items-center gap-2 rounded-lg border border-line px-3 py-2 text-left outline-ring hover:border-muted focus-visible:outline-2",
                        isOn && "bg-raised"
                      )}
                    >
                      <ConfigLogo config={config} />
                      <span className="min-w-0 flex-1 truncate font-mono">
                        {config}
                      </span>
                      {note && <span className="text-muted">{note}</span>}
                    </button>
                  </li>
                )
              })}
            </ul>
          </section>
        ))}
      </div>
    </>
  )
}
