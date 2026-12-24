import { expect, test } from "vitest"

import type { TrialListItem } from "@/lib/api"

import { MOST_MARKS, newestMarks } from "./newestMarks"

const trials = (count: number) =>
  Array.from({ length: count }, (_, i) => ({
    trial_id: `t${i}`,
  })) as TrialListItem[]

test("a full cell keeps its newest trials and counts the older ones", () => {
  const { drawn, notDrawn } = newestMarks(trials(MOST_MARKS + 3))
  expect(drawn).toHaveLength(MOST_MARKS)
  expect(drawn[0].trial_id).toBe("t3")
  expect(notDrawn).toBe(3)
  expect(newestMarks(trials(2))).toEqual({ drawn: trials(2), notDrawn: 0 })
})
