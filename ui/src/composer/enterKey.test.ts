import { describe, expect, it } from "vitest"

import { submitsOn } from "./enterKey"

const press = (
  key: string,
  more: Partial<Parameters<typeof submitsOn>[0]> = {}
) => ({
  key,
  shiftKey: false,
  ctrlKey: false,
  metaKey: false,
  altKey: false,
  isComposing: false,
  ...more,
})

describe("submitsOn", () => {
  it("sends on Enter and leaves Shift+Enter to the text box", () => {
    expect(submitsOn(press("Enter"), true)).toBe(true)
    expect(submitsOn(press("Enter", { shiftKey: true }), true)).toBe(false)
  })

  it("does not accept a proposal on Enter with nothing written", () => {
    expect(submitsOn(press("Enter"), false)).toBe(false)
    expect(submitsOn(press("Enter", { ctrlKey: true }), false)).toBe(true)
  })

  it("sends nothing on the Enter that ends an input method's composition", () => {
    expect(submitsOn(press("Enter", { isComposing: true }), true)).toBe(false)
  })
})
