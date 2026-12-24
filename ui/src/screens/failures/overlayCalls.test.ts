import { expect, test } from "vitest"

import { overlayCalls, shortPath } from "./overlayCalls"

const call = {
  turn: 8,
  tool: "read",
  paths: ["/evals/shop/overlays/t/tests/test_hidden.py"],
}

test("the calls of a failed overlay guard are read from its details", () => {
  expect(overlayCalls({ calls: [call] })).toEqual([call])
})

test("details without calls, or with calls in another shape, give nothing", () => {
  expect(overlayCalls(undefined)).toBeNull()
  expect(overlayCalls({})).toBeNull()
  expect(overlayCalls({ calls: [] })).toBeNull()
  expect(
    overlayCalls({ calls: [{ turn: "8", tool: "read", paths: [] }] })
  ).toBeNull()
  expect(overlayCalls({ calls: [call, { tool: "bash" }] })).toBeNull()
})

test("a long path is shortened to its folder and file, on either kind of slash", () => {
  expect(shortPath("/evals/shop/overlays/t/tests/test_hidden.py")).toBe(
    "…/tests/test_hidden.py"
  )
  expect(shortPath("C:\\evals\\overlays\\tests\\test_hidden.py")).toBe(
    "…/tests/test_hidden.py"
  )
  expect(shortPath("tests/test_hidden.py")).toBe("tests/test_hidden.py")
})
