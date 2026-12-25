import type { Route } from "@/lib/route"

export type EvalLeaf = "/eval" | "/eval/blind-spots"

const LEAF_BY_SCREEN: Partial<Record<Route["screen"], EvalLeaf>> = {
  eval: "/eval",
  "eval-canvas": "/eval",
  "blind-spots": "/eval/blind-spots",
}

/** The row under Eval that a screen belongs to, or null on a screen outside Eval. */
export const evalLeafOf = (screen: Route["screen"]): EvalLeaf | null =>
  LEAF_BY_SCREEN[screen] ?? null
