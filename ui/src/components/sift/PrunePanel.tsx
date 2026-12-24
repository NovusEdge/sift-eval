import { useEffect, useEffectEvent, useState } from "react"
import { createPortal } from "react-dom"

import { Button } from "@/components/ui/button"
import {
  type BlockName,
  PRUNE_BLOCKS,
  setHidden,
  setPointing,
  suggestedHidden,
  useHidden,
} from "@/lib/prune"

/** Marks this file's own controls, which pointing mode leaves alone. */
// The comment toolbar is the other development-only layer; it keeps its clicks in prune mode.
const OWN_UI =
  "[data-prune-ui], agentation-toolbar, [data-agentation-portal], [data-feedback-toolbar]"
const SHORTCUT = "Alt+Shift+P"

/** Swallowed outside those controls, so that pointing at a block does nothing else to it. */
const PRESS_EVENTS = [
  "pointerdown",
  "pointerup",
  "mousedown",
  "mouseup",
  "click",
  "dblclick",
  "auxclick",
  "contextmenu",
] as const

type Target = { name: BlockName; top: number; left: number }

/** Development only: hides blocks of the live page. See `lib/prune.ts`. */
export function PrunePanel() {
  const [isOn, setIsOn] = useState(false)

  const onKey = useEffectEvent((event: KeyboardEvent) => {
    if (event.altKey && event.shiftKey && event.code === "KeyP") {
      event.preventDefault()
      setIsOn(!isOn)
    }
  })
  useEffect(() => {
    const listen = (event: KeyboardEvent) => onKey(event)
    window.addEventListener("keydown", listen, true)
    return () => window.removeEventListener("keydown", listen, true)
  }, [])

  return (
    <>
      {/* Fits in the padding under the sidebar's last row, which it would otherwise cover. */}
      <Button
        data-prune-ui
        variant="outline"
        size="xs"
        aria-pressed={isOn}
        title={`Hide blocks by pointing at them (${SHORTCUT})`}
        className="fixed bottom-0 left-1 z-50"
        onClick={() => setIsOn(!isOn)}
      >
        Prune
      </Button>
      {isOn && <Pointing onDone={() => setIsOn(false)} />}
    </>
  )
}

function Pointing({ onDone }: { onDone: () => void }) {
  const hidden = useHidden()
  const dialog = useTopDialog()
  const [target, setTarget] = useState<Target | null>(null)
  const [undoable, setUndoable] = useState<BlockName[]>([])
  const [showsList, setShowsList] = useState(false)

  useEffect(() => {
    setPointing(true)
    return () => setPointing(false)
  }, [])

  function show(name: BlockName, isShown: boolean) {
    const next = new Set(hidden)
    if (isShown) next.delete(name)
    else next.add(name)
    setHidden(next)
  }

  const onPress = useEffectEvent((event: MouseEvent) => {
    const element = event.target as Element
    if (element.closest(OWN_UI)) return
    // Before anything on the page hears it: a dialog closes on a press outside itself.
    event.preventDefault()
    event.stopImmediatePropagation()
    if (event.type !== "click") return
    // A click made by the keyboard has no place on the screen.
    const block = event.detail
      ? blockAt(event.clientX, event.clientY, dialog)
      : element.closest<HTMLElement>("[data-block]")
    if (!block) return
    const name = block.dataset.block as BlockName
    const wasHidden = hidden.has(name)
    show(name, wasHidden)
    setUndoable((names) =>
      wasHidden ? names.filter((each) => each !== name) : [...names, name]
    )
    setTarget(null)
  })

  const onMove = useEffectEvent((event: PointerEvent) => {
    const block = (event.target as Element).closest(OWN_UI)
      ? null
      : blockAt(event.clientX, event.clientY, dialog)
    if (!block) return setTarget(null)
    // An element with `display: contents` has no box of its own.
    const box = (
      block.getClientRects().length ? block : (block.firstElementChild ?? block)
    ).getBoundingClientRect()
    setTarget({
      name: block.dataset.block as BlockName,
      top: Math.max(box.top - 22, 2),
      left: Math.max(box.left, 2),
    })
  })

  const onEscape = useEffectEvent((event: KeyboardEvent) => {
    if (event.key !== "Escape") return
    // Or the dialog under the pointer would close as well.
    event.preventDefault()
    event.stopImmediatePropagation()
    if (showsList) setShowsList(false)
    else onDone()
  })

  useEffect(() => {
    const press = (event: MouseEvent) => onPress(event)
    const move = (event: PointerEvent) => onMove(event)
    const escape = (event: KeyboardEvent) => onEscape(event)
    for (const type of PRESS_EVENTS) window.addEventListener(type, press, true)
    window.addEventListener("pointermove", move, true)
    window.addEventListener("keydown", escape, true)
    return () => {
      for (const type of PRESS_EVENTS)
        window.removeEventListener(type, press, true)
      window.removeEventListener("pointermove", move, true)
      window.removeEventListener("keydown", escape, true)
    }
  }, [])

  const at = `[data-block="${target?.name}"]`
  const last = undoable.at(-1)

  // Inside the open dialog, the one place that it neither covers, makes inert nor counts as
  // outside itself. Each part is a manual popover, which the browser draws over the whole
  // window whatever the dialog's own box and transform are.
  return createPortal(
    <>
      {target && (
        <>
          <style>{`${at},${at}.contents>*{outline:2px solid var(--color-accent)!important;outline-offset:-2px!important}`}</style>
          <div
            ref={showOnTop}
            popover="manual"
            className="pointer-events-none inset-auto m-0 rounded-sm border-0 bg-primary px-1.5 py-0.5 font-mono text-xs text-primary-foreground"
            style={{ top: target.top, left: target.left }}
          >
            {blockLabel(target.name)}
          </div>
        </>
      )}
      <div
        ref={showOnTop}
        data-prune-ui
        popover="manual"
        role="toolbar"
        aria-label="Prune"
        className="inset-auto bottom-3 left-1/2 m-0 flex -translate-x-1/2 items-center gap-2 overflow-visible rounded-md border border-accent bg-surface p-2 text-sm text-text shadow-lg"
      >
        {showsList && <BlockList hidden={hidden} onToggle={show} />}
        <Button
          variant="ghost"
          size="sm"
          aria-expanded={showsList}
          onClick={() => setShowsList(!showsList)}
        >
          <span aria-live="polite">{hidden.size} hidden</span>
        </Button>
        <Button
          variant="outline"
          size="sm"
          onClick={() => setHidden(suggestedHidden())}
        >
          The review&apos;s suggestion
        </Button>
        <Button variant="outline" size="sm" onClick={() => setHidden([])}>
          Show everything
        </Button>
        <Button
          variant="outline"
          size="sm"
          disabled={!last}
          title={last && `Show ${blockLabel(last)}`}
          onClick={() => {
            if (!last) return
            show(last, true)
            setUndoable(undoable.slice(0, -1))
          }}
        >
          Undo
        </Button>
        <Button size="sm" onClick={onDone}>
          Done
        </Button>
      </div>
    </>,
    dialog ?? document.body
  )
}

/** The names as switches, for what cannot be pointed at or has left no bar. */
function BlockList({
  hidden,
  onToggle,
}: {
  hidden: ReadonlySet<BlockName>
  onToggle: (name: BlockName, isShown: boolean) => void
}) {
  // Not at module level, where the call would keep the list in a production build.
  const groups = [...new Set(PRUNE_BLOCKS.map(({ group }) => group))]
  return (
    <div className="absolute bottom-full left-0 mb-2 flex max-h-[70svh] w-80 flex-col gap-4 overflow-y-auto rounded-md border border-line bg-surface p-3 shadow-lg">
      {groups.map((group) => (
        <fieldset key={group} className="flex flex-col gap-1">
          <legend className="mb-1 text-muted">{group}</legend>
          {PRUNE_BLOCKS.filter((each) => each.group === group).map(
            ({ name, label }) => (
              <label
                key={name}
                className="flex cursor-pointer items-start gap-2 py-0.5"
              >
                <input
                  type="checkbox"
                  role="switch"
                  checked={!hidden.has(name)}
                  onChange={(event) => onToggle(name, event.target.checked)}
                  className="mt-0.5 size-4 shrink-0 accent-accent"
                />
                <span className="min-w-0">
                  {label}
                  <span className="block font-mono text-xs text-muted">
                    {name}
                  </span>
                </span>
              </label>
            )
          )}
        </fieldset>
      ))}
    </div>
  )
}

const blockLabel = (name: BlockName) =>
  PRUNE_BLOCKS.find((each) => each.name === name)?.label ?? name

function showOnTop(element: HTMLElement | null) {
  if (element && !element.matches(":popover-open")) element.showPopover()
}

/**
 * The innermost named block under a point. It looks through what lies over a block, such as
 * the link that covers a whole card, but never past an open dialog to the page behind it.
 */
function blockAt(x: number, y: number, dialog: Element | null) {
  const scope = dialog ?? document.body
  let innermost: HTMLElement | null = null
  for (const element of document.elementsFromPoint(x, y)) {
    if (!scope.contains(element)) continue
    const block = element.closest<HTMLElement>("[data-block]")
    if (block && (!innermost || innermost.contains(block))) innermost = block
  }
  return innermost
}

/** The dialog over the page, if one is open: the last in the document is on top. */
function useTopDialog() {
  const [dialog, setDialog] = useState(findTopDialog)
  useEffect(() => {
    const observer = new MutationObserver(() => setDialog(findTopDialog()))
    observer.observe(document.body, {
      childList: true,
      subtree: true,
      attributes: true,
      attributeFilter: ["data-closed"],
    })
    return () => observer.disconnect()
  }, [])
  return dialog
}

function findTopDialog(): HTMLElement | null {
  const open = document.querySelectorAll<HTMLElement>(
    '[role="dialog"]:not([data-closed])'
  )
  return open[open.length - 1] ?? null
}
