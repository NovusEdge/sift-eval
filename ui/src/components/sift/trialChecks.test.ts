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

test("a trial is asked for once, and again after a failure", async () => {
  vi.mocked(fetchTrial)
    .mockRejectedValueOnce(new Error("down"))
    .mockResolvedValue(detail)

  await expect(loadChecks(trial("a"))).rejects.toThrow("down")
  await Promise.all([loadChecks(trial("a")), loadChecks(trial("a"))])
  await loadChecks(trial("a"))

  expect(fetchTrial).toHaveBeenCalledTimes(2)
  expect(heldChecks(trial("a"))).toHaveLength(1)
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
