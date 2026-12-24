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

// Laying out megabytes of text blocks the page for over a second.
const MOST_LINES = 500
const MOST_CHARACTERS = 50_000

/** The start of a long text, and how much of it is left out: nothing when it is short. */
export function firstPart(text: string): {
  shown: string
  /** Lines that are left out whole; a cut inside a line does not count that line. */
  hiddenLines: number
  hiddenCharacters: number
} {
  const shown = text
    .slice(0, MOST_CHARACTERS)
    .split("\n", MOST_LINES)
    .join("\n")
  const rest = text.slice(shown.length)
  if (rest.trim() === "") {
    return { shown, hiddenLines: 0, hiddenCharacters: 0 }
  }
  return {
    shown,
    hiddenLines: rest.trimEnd().split("\n").length - 1,
    hiddenCharacters: rest.length,
  }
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
