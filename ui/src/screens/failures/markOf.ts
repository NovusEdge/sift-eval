/**
 * The grid's button for a trial, or null when the filters leave the trial out. Looked up in the
 * page because the panel, which gives focus back to it, is no relative of the grid.
 */
export function markOf(trialId: string): HTMLElement | null {
  return document.querySelector<HTMLElement>(
    `[data-trial-id="${CSS.escape(trialId)}"] button`
  )
}
