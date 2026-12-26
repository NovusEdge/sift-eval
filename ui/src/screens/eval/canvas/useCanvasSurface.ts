import type { OnConnectEnd } from "@xyflow/react"
import { type KeyboardEvent, type PointerEvent, useRef, useState } from "react"

import { isOwnEvent } from "@/components/sift/ContextMenuParts"
import type { RadialItem } from "@/components/ui/radial-menu"

import type { CanvasDoc, CardKind } from "./canvasDoc"
import { KIND_KEY, nodeContext, selectedNodes } from "./canvasEdits"
import type { Tool } from "./CanvasTools"
import type { useCanvasActions } from "./useCanvasActions"
import { type WheelContext, type WheelItem, wheelFor } from "./wheels"

type Point = { x: number; y: number }
type Actions = ReturnType<typeof useCanvasActions>

const WHEEL_SEEN_KEY = "sift.canvas.wheelSeen"

const TOOL_KEYS: Record<string, Tool> = { v: "select", h: "move", l: "connect" }

/** The wheel: what a right-click, a key or a link dropped on empty canvas opens. */
export function useCanvasWheel({
  actions,
  canEdit,
  screenToFlow,
}: {
  actions: Actions
  canEdit: boolean
  screenToFlow: (point: Point) => Point
}) {
  /** What the wheel that is open was opened on. */
  const opened = useRef<{
    context: WheelContext
    at: Point
    /** The node a dropped link came from. */
    linkFrom: string | null
  }>(null)
  const [openAt, setOpenAt] = useState<
    (Point & { items: RadialItem[] }) | null
  >(null)
  const [wasSeen, setWasSeen] = useState(
    () => localStorage.getItem(WHEEL_SEEN_KEY) !== null
  )

  function prepare(context: WheelContext, at: Point, linkFrom: string | null) {
    opened.current = { context, at, linkFrom }
    localStorage.setItem(WHEEL_SEEN_KEY, "true")
    setWasSeen(true)
    const items = wheelFor(context)
    if (canEdit) return items
    return items.map((item) => {
      const isRead = item.action.type === "open" || item.action.type === "ask"
      return isRead ? item : { ...item, isDisabled: true }
    })
  }

  function open(context: WheelContext, at: Point, linkFrom: string | null) {
    setOpenAt({ ...at, items: prepare(context, at, linkFrom) })
  }

  function itemsAt({
    target,
    clientX,
    clientY,
  }: {
    target: EventTarget | null
    clientX: number
    clientY: number
  }) {
    const context = actions.contextAt(target)
    return context && prepare(context, { x: clientX, y: clientY }, null)
  }

  function onSelect(item: RadialItem) {
    if (!opened.current) return
    const { context, at, linkFrom } = opened.current
    const { action } = item as WheelItem
    if (linkFrom && action.type === "add") {
      actions.addLinked(action.kind, screenToFlow(at), linkFrom)
    } else {
      actions.run(action, context, at)
    }
  }

  const onConnectEnd: OnConnectEnd = (event, { isValid, fromNode }) => {
    if (isValid || !fromNode) return
    const { clientX: x, clientY: y } =
      "changedTouches" in event ? event.changedTouches[0] : event
    // `isValid` is null over empty canvas and over a node away from its handles alike.
    const under = document.elementFromPoint(x, y)
    const isEmpty =
      under?.closest(".react-flow__pane") &&
      !under.closest(".react-flow__node, .react-flow__edge")
    if (!isEmpty) return
    const context = { on: "pane", canPaste: false } as const
    // A tick later, or the release that ends the drag closes the wheel again.
    setTimeout(() => open(context, { x, y }, fromNode.id))
  }

  return {
    menuProps: {
      itemsAt,
      onSelect,
      openAt,
      onOpenAtClose: () => setOpenAt(null),
    },
    open,
    onConnectEnd,
    wasSeen,
  }
}

/** The canvas's keys, heard while focus is inside it and not in a text field. */
export function useCanvasKeys({
  actions,
  doc,
  canEdit,
  selected,
  onTool,
  onOpen,
  onWheel,
  screenToFlow,
}: {
  actions: Actions
  doc: CanvasDoc | null
  canEdit: boolean
  selected: ReadonlySet<string>
  onTool: (tool: Tool) => void
  onOpen: (id: string) => void
  onWheel: (context: WheelContext, at: Point, linkFrom: null) => void
  screenToFlow: (point: Point) => Point
}) {
  const pointer = useRef<Point>(null)

  function openWheelOnSelection(event: KeyboardEvent) {
    const [first] = selectedNodes(doc, selected)
    if (!first) return
    const box = document
      .querySelector(`.react-flow__node[data-id="${CSS.escape(first)}"]`)
      ?.getBoundingClientRect()
    const context = nodeContext(doc, selected, first)
    if (!box || !context) return
    // Also keeps the browser from following the key with its own menu.
    event.preventDefault()
    const x = box.x + box.width / 2
    onWheel(context, { x, y: box.y + box.height / 2 }, null)
  }

  function onCommandKey(event: KeyboardEvent, key: string) {
    const ids = selectedNodes(doc, selected)
    const hasText = !getSelection()?.isCollapsed
    if (key === "c" && !hasText) {
      actions.copy(ids)
    } else if (key === "v" && canEdit) {
      event.preventDefault()
      actions.paste(screenToFlow(pointer.current ?? centreOf(event)))
    } else if (key === "d") {
      // The browser would bookmark the page.
      event.preventDefault()
      if (canEdit) actions.duplicate(ids)
    }
  }

  function onEnter(event: KeyboardEvent) {
    const onControl = (event.target as Element).closest(
      "button, a, [role=toolbar]"
    )
    if (onControl || selected.size !== 1) return
    const [id] = selected
    if (!doc?.links.some((link) => link.id === id)) {
      // Or the same press acts on what the dialog focuses.
      event.preventDefault()
      onOpen(id)
    } else if (canEdit) actions.startLabel(id)
  }

  function onKeyDown(event: KeyboardEvent) {
    const target = event.target as Element
    // A menu's or the wheel's keys bubble here through React's tree.
    if (!isOwnEvent(event)) return
    if (target.closest("input, textarea, [contenteditable]")) return
    const key = event.key.toLowerCase()
    if (key === "contextmenu" || (event.shiftKey && key === "f10")) {
      openWheelOnSelection(event)
      return
    }
    if (event.altKey || event.repeat) return
    if (event.ctrlKey || event.metaKey) {
      if (!event.shiftKey) onCommandKey(event, key)
      return
    }
    if (key === "enter") {
      onEnter(event)
      return
    }
    // Here and not React Flow's `deleteKeyCode`, which hears the whole document.
    if (key === "delete" || key === "backspace") {
      if (canEdit) actions.removeSelected()
      return
    }
    const tool = TOOL_KEYS[key]
    if (tool) {
      if (canEdit || tool !== "connect") onTool(tool)
      return
    }
    const kind = (Object.keys(KIND_KEY) as CardKind[]).find(
      (one) => KIND_KEY[one]?.toLowerCase() === key
    )
    if (kind && canEdit) {
      event.preventDefault()
      actions.add(kind, screenToFlow(pointer.current ?? centreOf(event)))
    }
  }

  return {
    // So that a click on empty canvas leaves focus where the keys are heard.
    tabIndex: -1,
    onKeyDown,
    onPointerMove: (event: PointerEvent) => {
      pointer.current = { x: event.clientX, y: event.clientY }
    },
    onPointerDownCapture: (event: PointerEvent<HTMLElement>) => {
      // Focus taken during a press in the wheel or a menu would break its click.
      if (!isOwnEvent(event)) return
      if (!event.currentTarget.contains(document.activeElement)) {
        event.currentTarget.focus({ preventScroll: true })
      }
    },
  }
}

export function centreOf({ currentTarget }: { currentTarget: Element }): Point {
  const box = currentTarget.getBoundingClientRect()
  return { x: box.x + box.width / 2, y: box.y + box.height / 2 }
}
