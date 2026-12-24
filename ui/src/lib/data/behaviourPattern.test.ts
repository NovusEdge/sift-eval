import { describe, expect, it } from "vitest"

import { matchesPattern, tooWideMessage } from "./behaviourPattern"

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

describe("tooWideMessage", () => {
  it("refuses what would cover every behaviour of a kind", () => {
    expect(tooWideMessage("**")).toBe(
      "This would cover every tool and file. Narrow it."
    )
    expect(tooWideMessage("file:**")).toBe(
      "This would cover every file. Narrow it."
    )
    expect(tooWideMessage("tool:*")).toBe(
      "This would cover every tool. Narrow it."
    )
    expect(tooWideMessage("file:**/*?")).not.toBeNull()
  })

  it("judges by what matches, however the pattern is written", () => {
    expect(tooWideMessage("*:**")).toBe(
      "This would cover every tool and file. Narrow it."
    )
    expect(tooWideMessage("t*")).toBe("This would cover every tool. Narrow it.")
  })

  it("lets through a pattern that leaves some of a kind out", () => {
    expect(tooWideMessage("file:*")).toBeNull()
    expect(tooWideMessage("file:tests/**")).toBeNull()
    expect(tooWideMessage("file:app/*.py")).toBeNull()
    expect(tooWideMessage("file:app/**")).toBeNull()
    expect(tooWideMessage("**.py")).toBeNull()
    expect(tooWideMessage("tool:")).toBeNull()
    expect(tooWideMessage("")).toBeNull()
  })
})
