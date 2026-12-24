import { expect, it } from "vitest"

import { passRateSeries } from "./series"
import { testTrial } from "./testTrial"

it("gives one point per graded batch, oldest first, with each config that has a rate", () => {
  const early = { batch_id: "b1", started_at: "2026-12-01T00:00:00Z" }
  const late = { batch_id: "b2", started_at: "2026-12-02T00:00:00Z" }
  const ungraded = { batch_id: "b3", started_at: "2026-12-03T00:00:00Z" }
  const series = passRateSeries([
    testTrial({ ...ungraded, verdict: "error" }),
    testTrial({ ...late, verdict: "pass" }),
    testTrial({ ...late, config_slug: "fast", verdict: "error" }),
    testTrial({ ...early, verdict: "pass" }),
    testTrial({ ...early, verdict: "fail" }),
    testTrial({ ...early, config_slug: "fast", verdict: "fail" }),
  ])
  expect(series).toEqual([
    {
      batchId: "b1",
      startedAt: early.started_at,
      configs: {
        default: { rate: 0.5, trials: 2 },
        fast: { rate: 0, trials: 1 },
      },
    },
    {
      batchId: "b2",
      startedAt: late.started_at,
      configs: { default: { rate: 1, trials: 1 } },
    },
  ])
})
