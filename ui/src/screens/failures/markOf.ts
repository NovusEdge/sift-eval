/**
 * The grid's button for a trial, or null when the filters leave the trial out. Looked up in the
 * page because the panel, which gives focus back to it, is no relative of the grid. The grid
 * itself passes its own table as `root`.
 */
export function markOf(
  trialId: string,
  root: ParentNode = document
): HTMLElement | null {
  return root.querySelector<HTMLElement>(
    `[data-trial-id="${CSS.escape(trialId)}"] button`
  )
}
