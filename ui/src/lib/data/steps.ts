import type { ToolResultEvent, TraceEvent } from "../api"

export type StepKind = "read" | "edit" | "command" | "other"

export type Step = {
  /** Named "unnamed" where the trace has no name. */
  call: { name: string; args: Record<string, unknown> }
  /** Null when the trial ended before the tool answered. */
  result: ToolResultEvent | null
  kind: StepKind
  failed: boolean
}

const KIND_BY_TOOL = new Map<string, StepKind>([
  ["read", "read"],
  ["grep", "read"],
  ["glob", "read"],
  ["edit", "edit"],
  ["write", "edit"],
  ["bash", "command"],
  ["command_execution", "command"],
])

/** Ignores case, because Claude Code writes `Read` where pi writes `read`. */
export function stepKind(toolName: string): StepKind {
  return KIND_BY_TOOL.get(toolName.toLowerCase()) ?? "other"
}

/** One step for each tool call, in the order the calls were made. */
export function pairSteps(trace: readonly TraceEvent[]): Step[] {
  const steps: Step[] = []
  // A list for each id, since an agent that prints no ids gives every call an empty one.
  const unanswered = new Map<string, Step[]>()
  for (const event of trace) {
    if (event.type === "tool_call") {
      const { name, args } = event
      const step: Step = {
        call: { name: name || "unnamed", args: args ?? {} },
        result: null,
        kind: stepKind(name ?? ""),
        failed: false,
      }
      steps.push(step)
      const waiting = unanswered.get(event.id)
      if (waiting) waiting.push(step)
      else unanswered.set(event.id, [step])
    }
    if (event.type === "tool_result") {
      const step = unanswered.get(event.id)?.shift()
      if (!step) continue
      step.result = event
      step.failed = event.is_error ?? false
    }
  }
  return steps
}
