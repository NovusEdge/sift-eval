import { expect, it } from "vitest"

import { noTrialsMessage } from "./noTrialsMessage"
import { testTrial } from "./testTrial"

it("blames the filters only when the eval has trials", () => {
  const trial = testTrial({})
  expect(noTrialsMessage([], [])).toMatch(/^No trials yet/)
  expect(noTrialsMessage([trial], [])).toMatch(/filters/)
  expect(noTrialsMessage([trial], [trial])).toBe(false)
})
