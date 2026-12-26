import { useEffect, useState } from "react"

import { drafts } from "@/composer/drafts"
import { canvasCardPick, canvasStagePick, toggled } from "@/composer/picks"
import type { PagePick } from "@/lib/api"

import {
  addCard,
  addLink,
  type CanvasDoc,
  type CardKind,
  isCardId,
  newCardId,
  removeCards,
  removeLinks,
  reverseLink,
  updateCard,
} from "./canvasDoc"
import {
  type Clip,
  copyCards,
  linkContext,
  nodeContext,
  pasteCards,
  pinnedPlace,
  selectedNodes,
  stageTitle,
  tidyCards,
  topLeft,
} from "./canvasEdits"
import { ON_TOP } from "./CanvasTools"
import type { WheelAction, WheelContext } from "./wheels"

type Point = { x: number; y: number }

/** Outside the hook, so a copy outlives the canvas it was taken from. */
let clipboard: Clip = { cards: [], links: [] }

const DUPLICATE_OFFSET = { x: 24, y: 24 }

/** A link, or a note's pin, that waits for the click on its other end. */
export type Connecting = { from: string; isPin: boolean }

/** The link whose label is being typed, at this point of the window. */
export type Labelling = { id: string; x: number; y: number }

const elementOf = (part: "node" | "edge", id: string) =>
  document.querySelector(`.react-flow__${part}[data-id="${CSS.escape(id)}"]`)

function holdsSelection(element: Element): boolean {
  const selection = getSelection()
  return (
    selection !== null &&
    !selection.isCollapsed &&
    selection.containsNode(element, true)
  )
}

export function useCanvasActions({
  evalName,
  doc,
  change,
  selected,
  select,
  onOpen,
  screenToFlow,
}: {
  evalName: string
  doc: CanvasDoc | null
  change: (update: (doc: CanvasDoc) => CanvasDoc) => void
  selected: ReadonlySet<string>
  select: (ids: string[]) => void
  onOpen: (id: string) => void
  screenToFlow: (point: Point) => Point
}) {
  const [connecting, setConnecting] = useState<Connecting | null>(null)
  const [labelling, setLabelling] = useState<Labelling | null>(null)

  // On the window: focus is often outside the canvas after the wheel closes.
  useEffect(() => {
    if (!connecting) return
    function onEscape(event: KeyboardEvent) {
      if (event.key !== "Escape" || document.querySelector(ON_TOP)) return
      // A tick later, so that full screen still sees a link pending and stays.
      setTimeout(() => setConnecting(null))
    }
    // Capture, because an open tooltip stops the event before it bubbles to the window.
    window.addEventListener("keydown", onEscape, true)
    return () => window.removeEventListener("keydown", onEscape, true)
  }, [connecting])

  /** Null where the browser's own menu belongs. */
  function contextAt(target: EventTarget | null): WheelContext | null {
    if (!(target instanceof Element)) return null
    const isText = target.closest("input, textarea, [contenteditable]")
    if (isText || holdsSelection(target)) return null
    if (target.closest(".react-flow__panel")) return null
    const node = target.closest(".react-flow__node")
    if (node)
      return nodeContext(doc, selected, node.getAttribute("data-id") ?? "")
    const edge = target.closest(".react-flow__edge")
    if (edge) return linkContext(doc, edge.getAttribute("data-id") ?? "")
    // The box React Flow lays over a box selection, which covers its nodes.
    const [first] = selectedNodes(doc, selected)
    if (first && target.closest(".react-flow__nodesselection")) {
      return nodeContext(doc, selected, first)
    }
    return { on: "pane", canPaste: clipboard.cards.length > 0 }
  }

  function addPickToBar(pick: PagePick, id: string) {
    const address = location.pathname + location.search
    const chosen = { id, pick, marks: [], leftOut: [], address }
    drafts.change(evalName, {
      picks: toggled(drafts.read(evalName).picks, chosen),
    })
  }

  function ask(id: string) {
    const card = doc?.cards.find((one) => one.id === id)
    if (isCardId(id) && !card) return
    const pick = card
      ? canvasCardPick(card)
      : canvasStagePick(id, stageTitle(id))
    addPickToBar(pick, `canvas:${id}`)
  }

  /** A new empty card, selected and opened. */
  function add(
    kind: CardKind,
    place: Point,
    pinned_to: string | null = null
  ): string {
    const id = newCardId()
    const card = { kind, title: "", text: "", ...place, pinned_to }
    change((before) => addCard(before, card, id).doc)
    select([id])
    onOpen(id)
    return id
  }

  /** A new card at the end of a link from `from`. */
  function addLinked(kind: CardKind, place: Point, from: string) {
    const id = add(kind, place)
    change((before) => addLink(before, from, id))
  }

  /** A note pinned to whichever of `ids` reaches furthest right. */
  function addPinned(ids: string[]) {
    const corners = ids.flatMap((id) => {
      const box = elementOf("node", id)?.getBoundingClientRect()
      if (!box) return []
      return [{ id, ...screenToFlow({ x: box.right, y: box.top }) }]
    })
    if (corners.length === 0) return
    const corner = corners.reduce((best, one) => (one.x > best.x ? one : best))
    add("instruction", pinnedPlace(corner), corner.id)
  }

  function addClip(clip: Clip, offset: Point) {
    if (clip.cards.length === 0) return
    let added: string[] = []
    change((before) => {
      const pasted = pasteCards(before, clip, offset)
      added = pasted.ids
      return pasted.doc
    })
    select(added)
  }

  function copy(ids: readonly string[]) {
    const clip = doc && copyCards(doc, ids)
    if (clip && clip.cards.length > 0) clipboard = clip
  }

  /** The copied cards, with their top left one at `place`. */
  function paste(place: Point) {
    if (clipboard.cards.length === 0) return
    const from = topLeft(clipboard.cards)
    addClip(clipboard, { x: place.x - from.x, y: place.y - from.y })
  }

  function duplicate(ids: readonly string[]) {
    if (doc) addClip(copyCards(doc, ids), DUPLICATE_OFFSET)
  }

  /** A click on a node while connecting: its first end, or its other one. */
  function connect(id: string) {
    if (!connecting) {
      setConnecting({ from: id, isPin: false })
      select([id])
      return
    }
    const { from, isPin } = connecting
    if (id === from) return
    if (isPin) {
      change((before) => updateCard(before, from, { pinned_to: id }))
    } else {
      change((before) => addLink(before, from, id))
    }
    setConnecting(null)
  }

  function startLabel(linkId: string) {
    const box = elementOf("edge", linkId)?.getBoundingClientRect()
    if (!box) return
    const x = box.x + box.width / 2
    setLabelling({ id: linkId, x, y: box.y + box.height / 2 })
  }

  /** Stages and the eval's own lines are not in the document, so they stay. */
  function removeSelected() {
    const ids = [...selected]
    change((before) => removeLinks(removeCards(before, ids), ids))
  }

  function remove(context: WheelContext, ids: string[]) {
    if (context.on === "link") {
      change((before) => removeLinks(before, [context.linkId]))
      return
    }
    change((before) => removeCards(before, ids))
    if (context.on === "selection") {
      change((before) => removeLinks(before, [...selected]))
    }
  }

  function run(action: WheelAction, context: WheelContext, at: Point) {
    const ids =
      context.on === "selection"
        ? context.ids
        : context.on === "stage"
          ? [context.stageId]
          : context.on === "rough card" || context.on === "sticky"
            ? [context.cardId]
            : []
    switch (action.type) {
      case "add":
        add(action.kind, screenToFlow(at))
        break
      case "instruction":
        // A pin names a card or a stage, so a note on a link is left loose.
        if (ids.length > 0) addPinned(ids)
        else add("instruction", screenToFlow(at))
        break
      case "paste":
        paste(screenToFlow(at))
        break
      case "open":
      case "edit":
        onOpen(ids[0])
        break
      case "ask":
        ids.forEach(ask)
        break
      case "link":
      case "pin":
        setConnecting({ from: ids[0], isPin: action.type === "pin" })
        break
      case "copy":
        copy(ids)
        duplicate(ids)
        break
      case "delete":
        remove(context, ids)
        break
      case "label":
        if (context.on === "link") startLabel(context.linkId)
        break
      case "reverse":
        if (context.on === "link") {
          change((before) => reverseLink(before, context.linkId))
        }
        break
      case "tidy":
        change((before) => tidyCards(before, ids))
        break
    }
  }

  return {
    contextAt,
    run,
    ask,
    addPickToBar,
    add,
    addLinked,
    copy,
    paste,
    duplicate,
    removeSelected,
    connect,
    connecting,
    setConnecting,
    labelling,
    setLabelling,
    startLabel,
  }
}
