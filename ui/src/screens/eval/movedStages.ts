import type { XYPosition } from "@xyflow/react"

import { textStore } from "@/lib/settings"

/** Where the reader has dragged the canvas's stages to, by node id. */
export type MovedStages = Record<string, XYPosition>

function isPosition(value: unknown): value is XYPosition {
  if (typeof value !== "object" || value === null) return false
  const { x, y } = value as Record<string, unknown>
  return Number.isFinite(x) && Number.isFinite(y)
}

/** The stored text's positions. A stage with anything else keeps its own place. */
export function parseMovedStages(text: string | null): MovedStages {
  let stored: unknown
  try {
    stored = JSON.parse(text ?? "")
  } catch {
    return {}
  }
  if (typeof stored !== "object" || stored === null) return {}
  const positions = Object.entries(stored).filter(([, value]) =>
    isPosition(value)
  )
  return Object.fromEntries(positions)
}

/** One arrangement per eval, since the stages are named after the eval's checks. */
export function movedStagesStore(evalName: string) {
  const store = textStore(`sift.eval.layout.${evalName}`, () => localStorage)
  return {
    read: () => parseMovedStages(store.read()),
    write: (moved: MovedStages) => store.write(JSON.stringify(moved)),
  }
}
