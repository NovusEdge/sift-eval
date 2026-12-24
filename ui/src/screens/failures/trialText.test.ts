import { expect, it } from "vitest"

import { callText, firstPart, formatDuration } from "./trialText"

it("carries a rounded second into the next unit", () => {
  expect(formatDuration(42_400)).toBe("42s")
  expect(formatDuration(59_600)).toBe("1m 0s")
  expect(formatDuration(252_000)).toBe("4m 12s")
  expect(formatDuration(3_599_900)).toBe("1h 0m")
})

it("shows a duration under one second in milliseconds", () => {
  expect(formatDuration(1)).toBe("1ms")
  expect(formatDuration(999)).toBe("999ms")
  expect(formatDuration(1000)).toBe("1s")
})

it("cuts a long text at whole lines and counts what is left", () => {
  const lines = Array.from({ length: 60_000 }, (_, i) => `line ${i + 1}`)
  const { shown, hiddenLines, hiddenCharacters } = firstPart(lines.join("\n"))
  expect(shown.split("\n").at(-1)).toBe("line 500")
  expect(hiddenLines).toBe(59_500)
  expect(hiddenCharacters).toBe(lines.join("\n").length - shown.length)
})

it("cuts a text that is one long line", () => {
  expect(firstPart("x".repeat(60_000))).toEqual({
    shown: "x".repeat(50_000),
    hiddenLines: 0,
    hiddenCharacters: 10_000,
  })
})

it("leaves a text whole when only its last line break is over the limit", () => {
  expect(firstPart("ok\n".repeat(500)).hiddenCharacters).toBe(0)
  expect(firstPart("ok\n".repeat(501)).hiddenLines).toBe(1)
})

it("shows a call's main argument on one line, else every argument", () => {
  expect(callText({ args: { command: "ls\n  -la" } })).toBe("ls -la")
  expect(callText({ args: { command: ["bash", "-lc", "ls"] } })).toBe(
    "bash -lc ls"
  )
  expect(callText({ args: { content: "x", file_path: "a.py" } })).toBe("a.py")
  expect(callText({ args: { todos: [1] } })).toBe('{"todos":[1]}')
  expect(callText({ args: {} })).toBe("")
})
