/**
 * Each new object asks for the focus once. `isWanted` is asked after the render, when a
 * closing popup has left the page and the focus it held reads as lost.
 */
export type FocusRequest = { isWanted: () => boolean }
