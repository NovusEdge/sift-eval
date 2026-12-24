import { expect, it } from "vitest"

import { callLine } from "./callLine"

it("shows a call's command, and the arguments as received when they are no whole object", () => {
  const command = JSON.stringify({ command: "pytest -q\n  tests" })
  expect(callLine({ args_json: command, truncated: false })).toBe(
    "pytest -q tests"
  )
  expect(callLine({ args_json: '{"command": "pyt', truncated: true })).toBe(
    '{"command": "pyt'
  )
  expect(callLine({ args_json: "null", truncated: false })).toBe("null")
  expect(callLine({ args_json: '{"x": NaN}', truncated: false })).toBe(
    '{"x": NaN}'
  )
  expect(callLine({ args_json: "{}", truncated: false })).toBe("{}")
})
