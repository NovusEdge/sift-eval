import { describe, expect, it } from "vitest"

import { matchesPattern, refusalMessage } from "./behaviourPattern"

// The fixtures and the line dimming rely on this agreeing with `_pattern_regex` on the server.
describe("matchesPattern", () => {
  it("keeps * and ? inside one path segment, and lets ** cross them", () => {
    expect(matchesPattern("file:src/*.py", "file:src/app.py")).toBe(true)
    expect(matchesPattern("file:src/*.py", "file:src/auth/secret.py")).toBe(
      false
    )
    expect(matchesPattern("file:src/**", "file:src/auth/secret.py")).toBe(true)
    expect(matchesPattern("file:a?c", "file:a/c")).toBe(false)
  })

  it("reads everything else literally", () => {
    expect(matchesPattern("file:app/[id].ts", "file:app/[id].ts")).toBe(true)
    expect(matchesPattern("file:app/[id].ts", "file:app/i.ts")).toBe(false)
    expect(matchesPattern("file:a.py", "file:abpy")).toBe(false)
    expect(matchesPattern("file:app", "file:app/x.py")).toBe(false)
  })

  it("matches across a line break, and one code point for ?", () => {
    expect(matchesPattern("file:a**", "file:a\nb")).toBe(true)
    expect(matchesPattern("file:?", "file:\u{1F600}")).toBe(true)
  })
})

describe("refusalMessage", () => {
  it("refuses what would cover every behaviour of a kind", () => {
    expect(refusalMessage("**")).toBe(
      "This would cover every tool and file. Narrow it."
    )
    expect(refusalMessage("file:**")).toBe(
      "This would cover every file. Narrow it."
    )
    expect(refusalMessage("tool:*")).toBe(
      "This would cover every tool. Narrow it."
    )
    expect(refusalMessage("file:**/*?")).not.toBeNull()
  })

  it("judges by what matches, however the pattern is written", () => {
    expect(refusalMessage("*:**")).toBe(
      "This would cover every tool and file. Narrow it."
    )
    expect(refusalMessage("t*")).toBe("This would cover every tool. Narrow it.")
    // Every file behaviour has an "e", in its "file:" prefix, and a tool need not.
    expect(refusalMessage("**e**")).toBe(
      "This would cover every file. Narrow it."
    )
  })

  it("lets through a pattern that leaves some of a kind out", () => {
    // Each asks for a letter or a length, so some tool or file is left out.
    expect(refusalMessage("tool:*o*")).toBeNull()
    expect(refusalMessage("file:**/*o*")).toBeNull()
    expect(refusalMessage("tool:???")).toBeNull()
    expect(refusalMessage("file:*")).toBeNull()
    expect(refusalMessage("file:tests/**")).toBeNull()
    expect(refusalMessage("file:app/*.py")).toBeNull()
    expect(refusalMessage("file:app/**")).toBeNull()
    expect(refusalMessage("**.py")).toBeNull()
    expect(refusalMessage("tool:")).toBeNull()
    expect(refusalMessage("")).toBeNull()
  })

  it("refuses more stars than the server takes", () => {
    expect(refusalMessage(`file:${"*a".repeat(9)}`)).toBe(
      "A pattern can hold at most 8 '*'."
    )
  })
})
