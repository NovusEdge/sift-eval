import { describe, expect, it } from "vitest"

import { answerAfterFailure } from "./useApi"

describe("answerAfterFailure", () => {
  const error = new Error("The server answered 502")
  const loaded = { key: "a", data: ["trial"], error: null }

  it("keeps the data that loaded for the same key, however often it fails", () => {
    const once = answerAfterFailure(loaded, "a", error)
    expect(once).toEqual({ key: "a", data: ["trial"], error })
    expect(answerAfterFailure(once, "a", error)).toEqual(once)
  })

  it("gives the error alone when nothing has loaded for the key", () => {
    const errorAlone = { key: "b", data: null, error }
    expect(answerAfterFailure(null, "b", error)).toEqual(errorAlone)
    expect(answerAfterFailure(loaded, "b", error)).toEqual(errorAlone)
  })
})
