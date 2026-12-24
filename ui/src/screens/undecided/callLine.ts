import type { EvidenceCall } from "@/lib/api"
import { callText } from "@/screens/failures/trialText"

/**
 * A tool call on one line. Arguments that were cut, are no object, or say nothing show as
 * received.
 */
export function callLine({
  args_json,
  truncated,
}: Pick<EvidenceCall, "args_json" | "truncated">): string {
  if (truncated) return args_json
  const args = parsedArgs(args_json)
  if (typeof args !== "object" || args === null || Array.isArray(args)) {
    return args_json
  }
  return callText({ args: args as Record<string, unknown> }) || args_json
}

/** Undefined for NaN and Infinity, which sift writes and `JSON.parse` rejects. */
function parsedArgs(argsJson: string): unknown {
  try {
    return JSON.parse(argsJson)
  } catch {
    return undefined
  }
}
