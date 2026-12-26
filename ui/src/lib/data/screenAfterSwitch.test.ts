import { describe, expect, it } from "vitest"

import { screenAfterSwitch } from "./screenAfterSwitch"

describe("screenAfterSwitch", () => {
  it("stays on a screen every eval has", () => {
    expect(screenAfterSwitch("/e/shop/eval/proposals")).toBe("/eval/proposals")
    expect(screenAfterSwitch("/e/shop")).toBe("/")
  })

  it("leaves what belongs to one eval", () => {
    expect(screenAfterSwitch("/e/shop/trial/a/b/c")).toBe("/observations")
    expect(screenAfterSwitch("/e/shop/eval/proposals/p1")).toBe(
      "/eval/proposals"
    )
    expect(screenAfterSwitch("/e/shop/nowhere")).toBe("/")
  })
})
