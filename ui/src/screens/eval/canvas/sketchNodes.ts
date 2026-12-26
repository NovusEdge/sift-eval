import { type Edge, MarkerType, type Node } from "@xyflow/react"

import { type CanvasDoc, type SketchCard, type SketchLink } from "./canvasDoc"
import { KIND_OF } from "./cardKinds"

export type SketchNode = Node<
  { card: SketchCard; isSelected: boolean },
  "sketch"
>

export const ARROW = {
  type: MarkerType.ArrowClosed,
  color: "var(--color-muted)",
}

export function sketchNodes(
  doc: CanvasDoc,
  selected: ReadonlySet<string>
): SketchNode[] {
  return doc.cards.map((card) => ({
    id: card.id,
    type: "sketch",
    ariaLabel: `${KIND_OF[card.kind].label} card ${card.title || card.text}`,
    position: { x: card.x, y: card.y },
    data: { card, isSelected: selected.has(card.id) },
  }))
}

/** Ids of stages a link may end at, so links to stages that no longer exist are not drawn. */
export function drawableLinks(
  doc: CanvasDoc,
  stageIds: ReadonlySet<string>
): SketchLink[] {
  const ids = new Set([...stageIds, ...doc.cards.map(({ id }) => id)])
  return doc.links.filter(({ from, to }) => ids.has(from) && ids.has(to))
}

export function sketchEdges(doc: CanvasDoc): Edge[] {
  return doc.links.map(({ id, from, to, label }) => ({
    id,
    source: from,
    target: to,
    label: label || undefined,
    style: { stroke: "var(--color-muted)", strokeDasharray: "4 4" },
    markerEnd: ARROW,
  }))
}
