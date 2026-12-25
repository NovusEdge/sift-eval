import type { RepeatState } from "@/lib/data/consistency"

/** What a state is called, in legends, tooltips and names read out. */
export const REPEAT_NAMES: Record<RepeatState, string> = {
  fail: "fails every time",
  mixed: "mixed",
  pass: "passes every time",
}

/** Its column head. */
export const REPEAT_HEADS: Record<RepeatState, string> = {
  fail: "Fails",
  mixed: "Mixed",
  pass: "Passes",
}
