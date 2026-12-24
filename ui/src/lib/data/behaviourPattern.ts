/**
 * sift's wildcards, as `_pattern_regex` in undecided.py reads them: `**` matches anything,
 * `*` and `?` stay inside one path segment, the rest is literal. Unlike a shell glob, `[id]`
 * is no character class and `src/*.py` does not reach `src/auth/secret.py`.
 */
export function matchesPattern(pattern: string, behaviour: string): boolean {
  return patternRegex(pattern).test(behaviour)
}

const compiled = new Map<string, RegExp>()

function patternRegex(pattern: string): RegExp {
  let regex = compiled.get(pattern)
  if (regex) return regex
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
  regex = new RegExp(`^(?:${source})$`, "su")
  compiled.set(pattern, regex)
  return regex
}

export function hasWildcard(pattern: string): boolean {
  return /[*?]/.test(pattern)
}

// No path or tool name holds NUL, so only a pattern's wildcards can match these. They are
// longer than any run of `?` someone would type, and short enough that 8 stars match fast.
const NAME = "\0".repeat(16)
const ANY_TOOL = `tool:${NAME}`
const ANY_FILE = `file:${NAME}/${NAME}`
// The server's `_MAX_PATTERN_STARS`. Matching takes far longer with each star.
const MAX_PATTERN_STARS = 8

/**
 * Why a pattern cannot be saved from here, or null. The server saves `**`, which would
 * leave nothing on the undecided list for good, so the UI is what refuses it.
 */
export function refusalMessage(pattern: string): string | null {
  // Checked first, so that such a pattern is never matched in the page.
  if (pattern.split("*").length - 1 > MAX_PATTERN_STARS) {
    return `A pattern can hold at most ${MAX_PATTERN_STARS} '*'.`
  }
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
