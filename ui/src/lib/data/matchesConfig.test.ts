import { expect, it } from "vitest"

import { matchesConfig } from "./matchesConfig"

const SLUGS = ["fast", "fast@a", "faster"]
const kept = (config: string | undefined) =>
  SLUGS.filter((slug) => matchesConfig(slug, config))

it("keeps exactly the chosen slug, not the config's other models", () => {
  expect(kept("fast")).toEqual(["fast"])
  expect(kept("fast@a")).toEqual(["fast@a"])
})

it("keeps every slug without a filter", () => {
  expect(kept(undefined)).toEqual(SLUGS)
})
