import { expect, test, vi } from "vitest"

import { type CheckResult, fetchTrial, type TrialListItem } from "@/lib/api"

import { byConcern, heldChecks, loadChecks } from "./trialChecks"

vi.mock("@/lib/api", () => ({ fetchTrial: vi.fn() }))

const trial = (trial_id: string) =>
  ({ task: "t", config_slug: "c", trial_id, verdict: "fail" }) as TrialListItem

const check = (name: string, verdict: CheckResult["verdict"]) =>
  ({ name, verdict }) as CheckResult

const detail = { grade: { checks: [check("tests", "fail")] } } as Awaited<
  ReturnType<typeof fetchTrial>
>

test("a trial is asked for once, again after a failure, and again once the list is read again", async () => {
  vi.mocked(fetchTrial)
    .mockRejectedValueOnce(new Error("down"))
    .mockResolvedValue(detail)
  const listed = trial("a")

  await expect(loadChecks(listed)).rejects.toThrow("down")
  await Promise.all([loadChecks(listed), loadChecks(listed)])
  await loadChecks(listed)

  expect(fetchTrial).toHaveBeenCalledTimes(2)
  expect(heldChecks(listed)).toHaveLength(1)

  // The same trial from a list read again, as after a regrade.
  const listedAgain = trial("a")
  expect(heldChecks(listedAgain)).toBeUndefined()
  await loadChecks(listedAgain)
  expect(fetchTrial).toHaveBeenCalledTimes(3)
})

test("failed and undecided checks come first", () => {
  const ordered = byConcern([
    check("a", "pass"),
    check("b", "uncertain"),
    check("c", "skipped"),
    check("d", "fail"),
    check("e", "fail"),
  ])
  expect(ordered.map(({ name }) => name)).toEqual(["d", "e", "b", "a", "c"])
})
