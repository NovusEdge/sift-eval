/**
 * sift's wildcards, as `_pattern_regex` in undecided.py reads them: `**` matches anything,
 * `*` and `?` stay inside one path segment, the rest is literal. Unlike a shell glob, `[id]`
 * is no character class and `src/*.py` does not reach `src/auth/secret.py`.
 */
export function matchesPattern(pattern: string, behaviour: string): boolean {
  const source = pattern
    .split(/(\*\*|\*|\?)/)
    .map((part) => {
      if (part === "**") return ".*"
      if (part === "*") return "[^/]*"
      if (part === "?") return "[^/]"
      return part.replace(/[\\^$.*+?()[\]{}|]/g, "\\$&")
    })
    .join("")
  // `s` for Python's DOTALL, and `u` so that `?` takes one code point as it does there.
  return new RegExp(`^(?:${source})$`, "su").test(behaviour)
}

export function hasWildcard(pattern: string): boolean {
  return /[*?]/.test(pattern)
}

// NUL is in no path or tool name, so a pattern that matches these matches anything.
const ANY_TOOL = "tool:\0probe\0"
const ANY_FILE = "file:\0probe\0/\0probe\0"
// The server's `_MAX_PATTERN_STARS`.
const MAX_PATTERN_STARS = 8

/**
 * Why a pattern is too wide to save, or null. The server saves `**`, which would leave
 * nothing on the undecided list for good, so the UI is what refuses it.
 */
export function tooWideMessage(pattern: string): string | null {
  // The server refuses more, and matching many stars here could freeze the page.
  if (pattern.split("*").length - 1 > MAX_PATTERN_STARS) return null
  const isEveryTool = matchesPattern(pattern, ANY_TOOL)
  const isEveryFile = matchesPattern(pattern, ANY_FILE)
  if (!isEveryTool && !isEveryFile) return null
  const covered =
    isEveryTool && isEveryFile
      ? "every tool and file"
      : isEveryTool
        ? "every tool"
        : "every file"
  return `This would cover ${covered}. Narrow it.`
}
