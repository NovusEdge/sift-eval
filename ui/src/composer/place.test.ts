import { describe, expect, it } from "vitest"

import { placeOf, placeText } from "./place"

describe("placeOf", () => {
  it("names the screen and the filters set on it", () => {
    expect(placeOf("/observations?config=codex-low&task=patch-item")).toEqual({
      screen: "Observations",
      filters: ["config codex-low", "task patch-item"],
    })
  })

  it("leaves out what is no filter, and the filters of a screen without a filter bar", () => {
    expect(placeOf("/?fixtures=1&batch=all")).toEqual({
      screen: "Observations",
      filters: [],
    })
    expect(placeOf("/eval/proposals?config=codex-low")?.filters).toEqual([])
  })

  it("names a trial by its task and config", () => {
    const place = placeOf("/trial/patch-item/codex-low/20261224T171617Z-e0587d")
    expect(place && placeText(place)).toBe("Trial of patch-item · codex-low")
  })

  it("is null for no address and for one that is no screen", () => {
    expect(placeOf("")).toBeNull()
    expect(placeOf("/nowhere")).toBeNull()
  })
})
