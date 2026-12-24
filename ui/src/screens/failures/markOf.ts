/**
 * The button of a trial's mark on the page, or null when it has no mark there. Looked up in
 * the page because the panel, which gives focus back to it, is no relative of the marks.
 */
export function markOf(trialId: string): HTMLElement | null {
  return document.querySelector<HTMLElement>(
    `[data-trial-id="${CSS.escape(trialId)}"] button`
  )
}
