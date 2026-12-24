export type OverlayCall = { turn: number; tool: string; paths: string[] }

/**
 * The tool calls an `overlay_guard` check failed on: each named the folder that holds the
 * task's hidden tests. Null for any other check, and for details in a shape not known here,
 * so the check's notes are shown instead.
 */
export function overlayCalls(
  details: Record<string, unknown> | undefined
): OverlayCall[] | null {
  const calls = details?.calls
  if (!Array.isArray(calls) || calls.length === 0) return null
  const isCall = (call: unknown): call is OverlayCall =>
    typeof call === "object" &&
    call !== null &&
    typeof (call as OverlayCall).turn === "number" &&
    typeof (call as OverlayCall).tool === "string" &&
    Array.isArray((call as OverlayCall).paths) &&
    (call as OverlayCall).paths.every((path) => typeof path === "string")
  return calls.every(isCall) ? calls : null
}

/** The last two parts of a path, which name the file and the folder it is in. */
export function shortPath(path: string): string {
  const parts = path.split(/[\\/]/).filter(Boolean)
  return parts.length > 2 ? `…/${parts.slice(-2).join("/")}` : path
}
