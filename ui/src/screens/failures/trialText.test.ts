import { expect, it } from "vitest"

import { callText, formatDuration } from "./trialText"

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

it("shows a call's main argument on one line, else every argument", () => {
  expect(callText({ args: { command: "ls\n  -la" } })).toBe("ls -la")
  expect(callText({ args: { command: ["bash", "-lc", "ls"] } })).toBe(
    "bash -lc ls"
  )
  expect(callText({ args: { content: "x", file_path: "a.py" } })).toBe("a.py")
  expect(callText({ args: { todos: [1] } })).toBe('{"todos":[1]}')
  expect(callText({ args: {} })).toBe("")
})
