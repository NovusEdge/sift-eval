type Keys = Pick<
  KeyboardEvent,
  "key" | "shiftKey" | "ctrlKey" | "metaKey" | "altKey" | "isComposing"
>

/**
 * Whether a key press in the bar does what its main button does. Enter sends what is
 * written and Shift+Enter starts a new line. Enter on nothing written does nothing,
 * because on a proposal the main button is then Accept; Ctrl+Enter (Cmd+Enter on a Mac)
 * presses it whatever is written. Enter that ends an input method's composition, as in
 * Japanese or Chinese typing, picks the word and sends nothing.
 */
export function submitsOn(keys: Keys, hasText: boolean): boolean {
  if (keys.key !== "Enter" || keys.isComposing) return false
  if (keys.ctrlKey || keys.metaKey) return true
  if (keys.shiftKey || keys.altKey) return false
  return hasText
}
