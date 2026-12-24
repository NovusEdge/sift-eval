import { expect, it } from "vitest"

import { matchesConfig } from "./matchesConfig"

const SLUGS = ["fast", "fast@a", "fast@b", "faster@a"]
const kept = (config: string | undefined) =>
  SLUGS.filter((slug) => matchesConfig(slug, config))

it("lets a bare config name match its slugs, and nothing that only starts like it", () => {
  expect(kept("fast")).toEqual(["fast", "fast@a", "fast@b"])
})

it("matches a full slug alone, and everything without a filter", () => {
  expect(kept("fast@a")).toEqual(["fast@a"])
  expect(kept(undefined)).toEqual(SLUGS)
})
