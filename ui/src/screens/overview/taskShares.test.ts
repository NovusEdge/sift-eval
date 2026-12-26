import { expect, test } from "vitest"

import type { TrialListItem } from "@/lib/api"

import { passShares, ringRadius, RINGS } from "./taskShares"

const trial = (config_slug: string, task: string, verdict: string) =>
  ({ config_slug, task, verdict }) as TrialListItem

test("tasks run from easiest to hardest, and a share picks its ring", () => {
  const { tasks, spokesOf } = passShares([
    trial("a", "hard", "fail"),
    trial("b", "hard", "fail"),
    trial("a", "mid", "pass"),
    trial("b", "mid", "fail"),
    trial("a", "easy-z", "pass"),
    trial("a", "easy-b", "pass"),
  ])
  expect(tasks).toEqual(["easy-b", "easy-z", "mid", "hard"])
  expect(spokesOf("b").map((spoke) => spoke.task)).toEqual(tasks)

  expect([0, 0.5, 1].map((share) => ringRadius(share, false))).toEqual([
    RINGS.never,
    RINGS.sometimes,
    RINGS.always,
  ])
  expect(ringRadius(0.5, true)).toBeCloseTo((RINGS.never + RINGS.always) / 2)
})
