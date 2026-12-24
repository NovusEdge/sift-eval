import type { CheckVerdict, ToolCallEvent, TrialVerdict } from "@/lib/api"

export const VERDICT_TEXT: Record<TrialVerdict | CheckVerdict, string> = {
  pass: "passed",
  fail: "failed",
  uncertain: "undecided",
  error: "grading error",
  ungraded: "not graded",
  skipped: "not run",
}

/** "257ms", "42s", "4m 12s" or "1h 3m". */
export function formatDuration(ms: number): string {
  if (ms < 1000) return `${ms}ms`
  const seconds = Math.round(ms / 1000)
  if (seconds < 60) return `${seconds}s`
  const minutes = Math.floor(seconds / 60)
  if (minutes < 60) return `${minutes}m ${seconds % 60}s`
  return `${Math.floor(minutes / 60)}h ${minutes % 60}m`
}

/** The names Claude Code, Codex, pi and opencode give the argument that says what a call did. */
const MAIN_ARGUMENTS = [
  "command",
  "file_path",
  "filePath",
  "path",
  "pattern",
  "query",
  "url",
]

/** What a tool call was about, on one line: its command, file or pattern, else all arguments. */
export function callText({ args }: Pick<ToolCallEvent, "args">): string {
  const main = MAIN_ARGUMENTS.map((name) => args[name]).find(Boolean)
  const text = Array.isArray(main) ? main.join(" ") : main
  if (typeof text === "string") return text.replace(/\s+/g, " ").trim()
  return Object.keys(args).length > 0 ? JSON.stringify(args) : ""
}
