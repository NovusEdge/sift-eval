/**
 * The button of a trial's mark inside `root`, or null when it has no mark there. Looked up in
 * the page because the panel, which gives focus back to it, is no relative of the marks.
 */
export function markOf(
  trialId: string,
  root: ParentNode = document
): HTMLElement | null {
  return root.querySelector<HTMLElement>(
    `[data-trial-id="${CSS.escape(trialId)}"] button`
  )
}
