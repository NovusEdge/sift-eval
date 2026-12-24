import { expect, it } from "vitest"

import { avatarCells } from "./avatarCells"

it("draws the same creature for the same id, and another for another id", () => {
  expect(avatarCells("92bbf36fbd9e")).toEqual(avatarCells("92bbf36fbd9e"))
  expect(avatarCells("92bbf36fbd9e")).not.toEqual(avatarCells("92bbf36fbd9f"))
})

it("mirrors every row, so the creature has a face", () => {
  for (const row of avatarCells("1de335ccae69")) {
    expect(row).toHaveLength(7)
    expect(row).toEqual([...row].reverse())
  }
})
