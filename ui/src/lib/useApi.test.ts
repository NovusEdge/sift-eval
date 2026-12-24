import { describe, expect, it } from "vitest"

import { answerAfterChange, answerAfterFailure, combineAnswers } from "./useApi"

describe("answerAfterChange", () => {
  const add = (trials: string[]) => [...trials, "new"]

  it("leaves an answer without data as it is", () => {
    const failed = { key: "a", data: null, error: new Error("502") }
    expect(answerAfterChange(failed, add)).toEqual(failed)
    expect(answerAfterChange(null, add)).toBeNull()
  })

  it("changes the data held beside an error", () => {
    const error = new Error("502")
    const held = { key: "a", data: ["trial"], error }
    expect(answerAfterChange(held, add)).toEqual({
      key: "a",
      data: ["trial", "new"],
      error,
    })
  })
})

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

describe("combineAnswers", () => {
  const error = new Error("The server answered 502")
  const loaded = { data: "summary", error: null, loading: false }
  const loadedThenFailed = { data: "summary", error, loading: false }
  const loading = { data: null, error: null, loading: true }
  const failed = { data: null, error, loading: false }

  it("gives the data in order once every request has some", () => {
    const trials = { data: ["trial"], error: null, loading: false }
    expect(combineAnswers(loaded, trials)).toEqual({
      data: ["summary", ["trial"]],
      error: null,
      loading: false,
    })
  })

  it("gives the error of a failed refetch beside the data", () => {
    expect(combineAnswers(loaded, loadedThenFailed)).toEqual({
      data: ["summary", "summary"],
      error,
      loading: false,
    })
  })

  it("is loading, without data, while one request has nothing yet", () => {
    expect(combineAnswers(loaded, loading)).toEqual(loading)
  })

  it("is loading, not failed, when the only error is a failed refetch", () => {
    expect(combineAnswers(loadedThenFailed, loading)).toEqual(loading)
  })

  it("gives the error of a request that has no data", () => {
    expect(combineAnswers(loaded, failed)).toEqual(failed)
  })
})
