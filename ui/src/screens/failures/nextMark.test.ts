import { expect, it } from "vitest"

import type { GridRow } from "@/lib/data/grid"
import { testTrial } from "@/lib/data/testTrial"

import { nextMark } from "./nextMark"

/** Each text is one cell and each letter a trial's id. An empty text is a cell without trials. */
const rowsOf = (...rows: string[][]): GridRow[] =>
  rows.map((cells, row) => ({
    task: `task-${row}`,
    passRate: 1,
    cells: cells.map((ids, column) => ({
      config: `config-${column}`,
      trials: [...ids].map((id) => testTrial({ trial_id: id })),
      passed: ids.length,
    })),
  }))

const rows = rowsOf(["abc", "", "de"], ["f", "g", ""], ["hij", "", "klm"])
const moveFrom = (id: string, key: string) =>
  nextMark(rows, id, key)?.trial_id ?? null

it.each([
  ["b", "ArrowRight", "c"],
  ["c", "ArrowRight", "d"],
  ["d", "ArrowLeft", "c"],
  ["b", "Home", "a"],
  ["b", "End", "e"],
])("walks the row through its cells: %s, %s to %s", (from, key, to) => {
  expect(moveFrom(from, key)).toBe(to)
})

it.each([
  ["a", "ArrowDown", "f"],
  ["f", "ArrowDown", "h"],
  ["i", "ArrowUp", "f"],
  ["e", "ArrowDown", "l"],
  ["m", "ArrowUp", "e"],
])(
  "keeps the column, over shorter and empty cells: %s, %s to %s",
  (from, key, to) => {
    expect(moveFrom(from, key)).toBe(to)
  }
)

it.each([
  ["a", "ArrowLeft"],
  ["e", "ArrowRight"],
  ["a", "ArrowUp"],
  ["j", "ArrowDown"],
  ["g", "ArrowDown"],
  ["b", "Enter"],
  ["unknown", "ArrowRight"],
])("moves nowhere: %s, %s", (from, key) => {
  expect(moveFrom(from, key)).toBeNull()
})
