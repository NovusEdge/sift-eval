import { Fragment, useState } from "react"
import {
  Check,
  Copy,
  EyeOff,
  FileText,
  ShieldCheck,
  TriangleAlert,
  Undo2,
  Wrench,
} from "lucide-react"

import { Button } from "@/components/ui/button"
import {
  ContextMenu,
  ContextMenuContent,
  ContextMenuItem,
  ContextMenuSeparator,
  ContextMenuSub,
  ContextMenuSubContent,
  ContextMenuSubTrigger,
  ContextMenuTrigger,
} from "@/components/ui/context-menu"
import {
  Combobox,
  ComboboxContent,
  ComboboxEmpty,
  ComboboxInput,
  ComboboxItem,
  ComboboxList,
  ComboboxTrigger,
} from "@/components/ui/combobox"
import { cn } from "@/lib/utils"
import {
  ALREADY_DECIDED,
  CHECKS,
  DECISIONS_FILE,
  INCOMPLETE,
  TOTAL_TRIALS,
  UNDECIDED,
  type Behaviour,
} from "@/sample-data"

// "ignored", or the name of the check that reads the behaviour.
type Decision = string

function decisionToml(behaviour: string, decision: Decision | undefined) {
  const outcome =
    decision === undefined || decision === "ignored"
      ? "ignored = true"
      : `check = "${decision}"`
  return `[[decisions]]\nbehaviour = "${behaviour}"\n${outcome}\n`
}

function BehaviourName({ behaviour }: { behaviour: string }) {
  const [kind, name] = behaviour.split(/:(.*)/)
  const Icon = kind === "tool" ? Wrench : FileText
  return (
    <span className="flex min-w-0 items-center gap-2">
      <Icon aria-label={kind} className="size-4 shrink-0 text-muted-foreground" />
      <span className="truncate font-mono text-sm">{name}</span>
    </span>
  )
}

function TrialShare({ trials }: { trials: number }) {
  return (
    <span className="flex items-center gap-2">
      <span className="h-1.5 w-24 overflow-hidden rounded-full bg-muted">
        <span
          className="block h-full rounded-full bg-foreground/70"
          style={{ width: `${(trials / TOTAL_TRIALS) * 100}%` }}
        />
      </span>
      <span className="w-6 text-right text-sm text-muted-foreground tabular-nums">
        {trials}
      </span>
    </span>
  )
}

function SaveActions({
  decision,
  onDecide,
}: {
  decision: Decision | undefined
  onDecide: (decision: Decision | undefined) => void
}) {
  if (decision !== undefined) {
    return (
      <>
        <span className="flex items-center gap-1 text-sm text-muted-foreground">
          {decision === "ignored" ? (
            <EyeOff className="size-3.5" />
          ) : (
            <ShieldCheck className="size-3.5" />
          )}
          {decision}
        </span>
        <Button
          variant="ghost"
          size="icon-sm"
          title="Undo"
          aria-label="Undo"
          onClick={() => onDecide(undefined)}
        >
          <Undo2 />
        </Button>
      </>
    )
  }
  return (
    <>
      <Button
        variant="ghost"
        size="icon-sm"
        title="Ignore: this does not matter for the eval"
        aria-label="Ignore"
        onClick={() => onDecide("ignored")}
      >
        <EyeOff />
      </Button>
      <Combobox
        items={CHECKS}
        onValueChange={(check: string | null) => onDecide(check ?? undefined)}
      >
        <ComboboxTrigger
          className="[&>svg:last-child]:hidden"
          render={
            <Button
              variant="ghost"
              size="icon-sm"
              title="Checked by: a check in the eval already looks at this"
              aria-label="Checked by"
            />
          }
        >
          <ShieldCheck />
        </ComboboxTrigger>
        <ComboboxContent align="end" className="w-64 min-w-64">
          <ComboboxInput showTrigger={false} placeholder="Which check looks at this?" />
          <ComboboxEmpty>No such check</ComboboxEmpty>
          <ComboboxList>
            {(check: string) => (
              <ComboboxItem key={check} value={check}>
                {check}
              </ComboboxItem>
            )}
          </ComboboxList>
        </ComboboxContent>
      </Combobox>
    </>
  )
}

function CoveredBySubmenu({ onPick }: { onPick: (check: string) => void }) {
  const [query, setQuery] = useState("")
  const matches = CHECKS.filter((check) => check.includes(query.toLowerCase()))
  return (
    <ContextMenuSub>
      <ContextMenuSubTrigger>
        <ShieldCheck /> Checked by
      </ContextMenuSubTrigger>
      <ContextMenuSubContent className="w-64">
        <input
          autoFocus
          value={query}
          placeholder="Which check looks at this?"
          aria-label="Find a check"
          className="mb-1 h-8 w-full rounded-md bg-input/30 px-2 text-sm outline-none placeholder:text-muted-foreground"
          onChange={(event) => setQuery(event.target.value)}
          // The menu treats typed characters as jump-to-item; arrows, Enter
          // and Escape still reach it so the list stays keyboard-driven.
          onKeyDown={(event) => {
            const isTyping = event.key.length === 1 || event.key === "Backspace"
            if (isTyping) event.stopPropagation()
          }}
        />
        {matches.map((check) => (
          <ContextMenuItem key={check} onClick={() => onPick(check)}>
            {check}
          </ContextMenuItem>
        ))}
        {matches.length === 0 && (
          <div className="px-2 py-1.5 text-sm text-muted-foreground">
            No such check
          </div>
        )}
      </ContextMenuSubContent>
    </ContextMenuSub>
  )
}

function CopyAction({ behaviour }: { behaviour: string }) {
  const [isCopied, setIsCopied] = useState(false)
  return (
    <Button
      variant="ghost"
      size="icon-sm"
      title="Copy an entry for the decisions file"
      aria-label="Copy an entry for the decisions file"
      onClick={() => {
        void navigator.clipboard.writeText(decisionToml(behaviour, undefined))
        setIsCopied(true)
      }}
    >
      {isCopied ? <Check /> : <Copy />}
    </Button>
  )
}

/**
 * The behaviours nobody has decided on. With `canSave` each line is settled in
 * place; without it the page only reads, and a line is settled by editing the
 * decisions file.
 */
export function UndecidedList({ canSave }: { canSave: boolean }) {
  const [decisions, setDecisions] = useState<Record<string, Decision>>({})
  const total = ALREADY_DECIDED + UNDECIDED.length
  const decided = ALREADY_DECIDED + Object.keys(decisions).length

  function decide(item: Behaviour, decision: Decision | undefined) {
    setDecisions((current) => {
      const next = { ...current }
      if (decision === undefined) delete next[item.behaviour]
      else next[item.behaviour] = decision
      return next
    })
  }

  return (
    <div className="mx-auto flex max-w-2xl flex-col gap-8 p-10">
      <header className="flex items-end justify-between">
        <div>
          <div className="text-4xl font-medium tabular-nums">
            {decided}
            <span className="text-muted-foreground"> / {total}</span>
          </div>
          <div className="text-sm text-muted-foreground">decided</div>
        </div>
        <code className="text-xs text-muted-foreground">{DECISIONS_FILE}</code>
      </header>

      <ul className="flex flex-col divide-y">
        {UNDECIDED.map((item) => {
          const decision = decisions[item.behaviour]
          const row = (
            <li
              title={item.tasks.join(", ")}
              className={cn(
                "flex items-center gap-4 py-2.5",
                decision !== undefined && "opacity-50"
              )}
            >
              <span className="min-w-0 flex-1">
                <BehaviourName behaviour={item.behaviour} />
              </span>
              <TrialShare trials={item.trials} />
              <span className="flex w-44 items-center justify-end gap-1">
                {canSave ? (
                  <SaveActions
                    decision={decision}
                    onDecide={(next) => decide(item, next)}
                  />
                ) : (
                  <CopyAction behaviour={item.behaviour} />
                )}
              </span>
            </li>
          )
          if (!canSave) return <Fragment key={item.behaviour}>{row}</Fragment>
          return (
            <ContextMenu key={item.behaviour}>
              <ContextMenuTrigger render={row} />
              <ContextMenuContent>
                <ContextMenuItem onClick={() => decide(item, "ignored")}>
                  <EyeOff /> Ignore
                </ContextMenuItem>
                <CoveredBySubmenu onPick={(check) => decide(item, check)} />
                {decision !== undefined && (
                  <>
                    <ContextMenuSeparator />
                    <ContextMenuItem onClick={() => decide(item, undefined)}>
                      <Undo2 /> Undo
                    </ContextMenuItem>
                  </>
                )}
              </ContextMenuContent>
            </ContextMenu>
          )
        })}
      </ul>

      <section className="flex flex-col gap-2 text-sm text-muted-foreground">
        {INCOMPLETE.map((item) => (
          <div key={item.reason} className="flex items-center gap-2">
            <TriangleAlert className="size-4 text-amber-500" />
            <span className="tabular-nums">{item.trials}</span>
            {item.reason}
          </div>
        ))}
      </section>
    </div>
  )
}
