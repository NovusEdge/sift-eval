import { useNodesInitialized, useReactFlow } from "@xyflow/react"
import {
  Hand,
  Maximize2,
  MessageSquarePlus,
  Minimize2,
  MousePointer2,
  Plus,
  Scan,
  Spline,
  Undo2,
  ZoomIn,
  ZoomOut,
} from "lucide-react"
import { useCallback, useEffect, useEffectEvent, useRef, useState } from "react"

import {
  ToolRail,
  ToolRailButton,
  ToolRailSeparator,
} from "@/components/sift/ToolRail"

import { AddMenu } from "./AddMenu"
import type { CardKind } from "./canvasDoc"

export type Tool = "select" | "move" | "connect"

/** The tool rail's width with its margins: the first stage starts to the right of it. */
const TOOLS_WIDTH = 80

// Below 0.7 the counts are too small to read, so in a narrow window the end of the row is
// a drag away.
export const FIT_VIEW = {
  padding: { top: "4%", right: "4%", bottom: "4%", left: `${TOOLS_WIDTH}px` },
  minZoom: 0.7,
  maxZoom: 1,
} as const

/** An open drawer, dialog or menu, which takes Escape before the canvas does. */
export const ON_TOP =
  '[role="dialog"]:not([data-closed]), [role="menu"]:not([data-closed])'

/** Disabled, but still under the pointer, so that its tooltip says why. */
const DISABLED_WITH_REASON = "aria-disabled:pointer-events-auto"

/**
 * The canvas's buttons: the pointer's tools, add a card, zoom, fit, put the stages back,
 * full screen, and put the sketch in the prompt bar.
 */
export function CanvasTools({
  tool,
  onToolChange,
  canEdit,
  isReadOnly,
  onAdd,
  onAskCanvas,
  hasMoved,
  onPutBack,
  isFull,
  onFullChange: onChange,
  isBusy,
}: {
  tool: Tool
  onToolChange: (tool: Tool) => void
  canEdit: boolean
  isReadOnly: boolean
  onAdd: (kind: CardKind) => void
  /** Null while there is no canvas document. */
  onAskCanvas: (() => void) | null
  hasMoved: boolean
  onPutBack: () => void
  isFull: boolean
  onFullChange: (isFull: boolean) => void
  /** Something on the canvas takes the next Escape, so full screen stays. */
  isBusy: boolean
}) {
  const [addAnchor, setAddAnchor] = useState<Element | null>(null)
  const flow = useReactFlow()
  const { zoomIn, zoomOut } = flow
  const fit = useCallback(async () => {
    await flow.fitView(FIT_VIEW)
    // A row too wide for the window is centred, which puts its first stage under the
    // tools. The row is read from the left, so it starts there and its end is cut instead.
    const { x, y, zoom } = flow.getViewport()
    const left = flow.getNodesBounds(flow.getNodes()).x * zoom + x
    if (left < TOOLS_WIDTH) {
      void flow.setViewport({ x: x + TOOLS_WIDTH - left, y, zoom })
    }
  }, [flow])
  const areStagesMeasured = useNodesInitialized()
  // A node that appears later, such as a sketch card, is unmeasured for a moment and
  // flips `areStagesMeasured`. Fitting again then would drop the reader's pan and zoom.
  const fittedAtFull = useRef<boolean>(null)
  useEffect(() => {
    if (!areStagesMeasured || fittedAtFull.current === isFull) return
    // A frame later, when the canvas has its new size.
    const frame = requestAnimationFrame(() => {
      fittedAtFull.current = isFull
      void fit()
    })
    return () => cancelAnimationFrame(frame)
  }, [isFull, areStagesMeasured, fit])

  const onEscape = useEffectEvent((event: KeyboardEvent) => {
    // Not `defaultPrevented`: a tool's tooltip prevents it too, and the canvas would then
    // need a second Escape.
    const isOnTop = document.querySelector(ON_TOP)
    if (event.key === "Escape" && !isOnTop && !isBusy) onChange(false)
  })
  useEffect(() => {
    if (!isFull) return
    // Capture, because an open tooltip stops the event before it bubbles to the window.
    window.addEventListener("keydown", onEscape, true)
    return () => window.removeEventListener("keydown", onEscape, true)
  }, [isFull])

  const readOnlyReason = isReadOnly ? "Sample data is read only" : null
  return (
    <ToolRail label="Canvas tools">
      <ToolRailButton
        label="Select"
        shortcut="V"
        isPicked={tool === "select"}
        onClick={() => onToolChange("select")}
      >
        <MousePointer2 />
      </ToolRailButton>
      <ToolRailButton
        label="Move"
        shortcut="H"
        isPicked={tool === "move"}
        onClick={() => onToolChange("move")}
      >
        <Hand />
      </ToolRailButton>
      <ToolRailButton
        label={readOnlyReason ?? "Connect"}
        shortcut={readOnlyReason ? undefined : "L"}
        isPicked={tool === "connect"}
        aria-disabled={!canEdit}
        className={DISABLED_WITH_REASON}
        onClick={() => canEdit && onToolChange("connect")}
      >
        <Spline />
      </ToolRailButton>
      <ToolRailSeparator />
      <ToolRailButton
        label={readOnlyReason ?? "Add a card"}
        aria-disabled={!canEdit}
        aria-haspopup="menu"
        aria-expanded={addAnchor !== null}
        className={DISABLED_WITH_REASON}
        onClick={(event) => canEdit && setAddAnchor(event.currentTarget)}
      >
        <Plus />
      </ToolRailButton>
      <AddMenu
        anchor={addAnchor}
        onClose={() => setAddAnchor(null)}
        onAdd={onAdd}
      />
      <ToolRailSeparator />
      {/* Not a bare plus: the one above adds a card. */}
      <ToolRailButton label="Zoom in" onClick={() => void zoomIn()}>
        <ZoomIn />
      </ToolRailButton>
      <ToolRailButton label="Zoom out" onClick={() => void zoomOut()}>
        <ZoomOut />
      </ToolRailButton>
      <ToolRailButton label="Fit to the window" onClick={() => void fit()}>
        <Scan />
      </ToolRailButton>
      {/* Always there: unmounting it on click would drop keyboard focus. */}
      <ToolRailButton
        label="Put the stages back"
        aria-disabled={!hasMoved}
        onClick={onPutBack}
      >
        <Undo2 />
      </ToolRailButton>
      <ToolRailButton
        label={isFull ? "Leave full screen" : "Full screen"}
        shortcut={isFull ? "Esc" : undefined}
        onClick={() => onChange(!isFull)}
      >
        {isFull ? <Minimize2 /> : <Maximize2 />}
      </ToolRailButton>
      <ToolRailSeparator />
      <ToolRailButton
        label="Add the canvas to the prompt bar"
        aria-disabled={!onAskCanvas}
        onClick={() => onAskCanvas?.()}
      >
        <MessageSquarePlus />
      </ToolRailButton>
    </ToolRail>
  )
}
