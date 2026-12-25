import { Combobox as ComboboxPrimitive } from "@base-ui/react/combobox"
import { ChevronsUpDown, LayoutGrid, Search } from "lucide-react"
import type { ReactNode } from "react"

import { formatDayTime } from "@/components/sift/format"
import { PassRate } from "@/components/sift/PassRate"
import {
  Combobox,
  ComboboxContent,
  ComboboxItem,
  ComboboxList,
} from "@/components/ui/combobox"
import type { EvalEntry } from "@/lib/api"
import { byLastRun, evalTitle } from "@/lib/data/evalList"
import { evalPath, matchRoute, navigate, screenPathIn } from "@/lib/route"
import { cn } from "@/lib/utils"

import { EvalMoon } from "./EvalMoon"

/** The last row of the list, an item so that the arrow keys reach it. */
const HOME = "home"

type Item = EvalEntry | typeof HOME

/** The eval's name in the sidebar, which opens a list of the evals served. */
export function EvalSwitcher({
  evals,
  current,
  isCollapsed,
  mark,
}: {
  evals: readonly EvalEntry[]
  /** The eval the address names. */
  current: string
  isCollapsed: boolean
  /** The moon that says whether anything is loading. */
  mark: ReactNode
}) {
  const items: Item[] = [...byLastRun(evals), HOME]
  const entry = evals.find(({ name }) => name === current) ?? null

  function pick(item: Item | null) {
    if (item === HOME) navigate("/", { leavesEval: true })
    else if (item?.name && item.name !== current) {
      const path = evalPath(item.name, screenAfterSwitch())
      navigate(path, { leavesEval: true })
    }
  }

  return (
    <Combobox
      items={items}
      value={entry}
      onValueChange={pick}
      filter={matches}
      isItemEqualToValue={(item: Item, value: Item) =>
        keyOf(item) === keyOf(value)
      }
      // So that Enter after typing picks the first match.
      autoHighlight
    >
      <ComboboxPrimitive.Trigger
        aria-label={`Eval: ${current}. Switch eval`}
        title={current}
        className="flex w-full cursor-pointer items-center gap-2 overflow-hidden rounded-sm border border-line px-[5px] py-1.5 text-left outline-none hover:bg-raised focus-visible:ring-2 focus-visible:ring-ring data-popup-open:border-accent data-popup-open:bg-raised"
      >
        {mark}
        <span
          className={cn(
            "min-w-0 flex-1 font-mono transition-opacity duration-200 motion-reduce:transition-none",
            isCollapsed && "opacity-0"
          )}
        >
          <span className="block truncate text-base leading-5">{current}</span>
          <span className="block truncate text-xs text-muted">
            {entry?.project}
          </span>
        </span>
        {!isCollapsed && (
          <ChevronsUpDown aria-hidden className="size-4 shrink-0 text-muted" />
        )}
      </ComboboxPrimitive.Trigger>
      <ComboboxContent className="w-96 min-w-0" aria-label="Switch eval">
        <label className="flex items-center gap-3 border-b border-line px-4">
          <Search aria-hidden className="size-4 text-muted" />
          <ComboboxPrimitive.Input
            aria-label="Find an eval"
            placeholder="Find an eval"
            className="h-11 w-full bg-transparent font-mono text-sm outline-none placeholder:text-muted"
          />
        </label>
        <ComboboxList>
          {(item: Item) =>
            item === HOME ? (
              <ComboboxItem
                key={HOME}
                value={item}
                className="mt-1 gap-3 border-t border-line px-2.5 py-2.5"
              >
                <LayoutGrid aria-hidden className="text-muted" />
                All evals
              </ComboboxItem>
            ) : (
              <ComboboxItem
                key={item.path}
                value={item}
                disabled={!isServed(item)}
                // The right padding stays clear for the current eval's check mark.
                className="gap-3 py-2 pl-2.5"
              >
                <Option entry={item} />
              </ComboboxItem>
            )
          }
        </ComboboxList>
      </ComboboxContent>
    </Combobox>
  )
}

function Option({ entry }: { entry: EvalEntry }) {
  let when = "never run"
  if (entry.error) when = "could not load"
  else if (entry.last_run_at) {
    when = formatDayTime(entry.last_run_at, { hasZone: false })
  }
  return (
    <>
      <EvalMoon size={20} />
      <span
        className="min-w-0 flex-1 font-mono"
        title={entry.error ?? undefined}
      >
        <span className="block truncate">{evalTitle(entry)}</span>
        <span className="block truncate text-xs text-muted">
          {entry.project}
          <span className="px-1.5">·</span>
          <span className={entry.error ? "text-fail" : undefined}>{when}</span>
        </span>
      </span>
      <span className="font-mono text-base font-bold">
        <PassRate
          rate={entry.lead?.pass_rate ?? null}
          gradedTrials={entry.lead?.graded ?? 0}
        />
      </span>
    </>
  )
}

const keyOf = (item: Item) => (item === HOME ? HOME : item.path)

/** An eval with an error has no screens to go to. */
const isServed = (entry: EvalEntry) => entry.name !== null && !entry.error

function matches(item: Item, query: string): boolean {
  if (item === HOME) return true
  const text = `${evalTitle(item)} ${item.project}`.toLowerCase()
  return text.includes(query.trim().toLowerCase())
}

/** The screen stays, but one eval's trial is no other's. */
function screenAfterSwitch(): string {
  const path = screenPathIn(location.pathname)
  const { screen } = matchRoute(path)
  if (screen === "trial") return "/failures"
  return screen === "not-found" ? "/" : path
}
