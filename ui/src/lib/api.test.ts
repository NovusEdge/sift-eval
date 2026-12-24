import { afterEach, describe, expect, it, vi } from "vitest"

import { fetchSummary, fetchTrial, fetchTrials } from "./api"

function serverAnswers(response: Response) {
  const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(response)
  vi.stubGlobal("location", { search: "" })
  vi.stubGlobal("fetch", fetchMock)
  return fetchMock
}

afterEach(() => vi.unstubAllGlobals())

describe("requests to the server", () => {
  it("throws the server's own error message", async () => {
    serverAnswers(Response.json({ error: "Trial not found" }, { status: 404 }))
    await expect(fetchTrial("t", "c", "id")).rejects.toMatchObject({
      name: "ApiError",
      status: 404,
      message: "Trial not found",
    })
  })

  it("still throws an ApiError when the error body is not JSON", async () => {
    serverAnswers(new Response("", { status: 500 }))
    await expect(fetchSummary()).rejects.toMatchObject({
      name: "ApiError",
      status: 500,
    })
  })

  it("sends only the filters that are set", async () => {
    const fetchMock = serverAnswers(Response.json([]))
    await fetchTrials({ config: "default@gpt x", task: "", verdict: "fail" })
    const url = new URL(String(fetchMock.mock.calls[0][0]), "http://host")
    expect(Object.fromEntries(url.searchParams)).toEqual({
      config: "default@gpt x",
      verdict: "fail",
    })
  })
})

describe("with ?fixtures=1", () => {
  it("answers every request without the network", async () => {
    const fetchMock = serverAnswers(Response.json(null))
    vi.stubGlobal("location", { search: "?view=failures&fixtures=1" })

    const [trial] = await fetchTrials({ verdict: "fail" })
    const detail = await fetchTrial(
      trial.task,
      trial.config_slug,
      trial.trial_id
    )
    const summary = await fetchSummary()

    expect(detail.grade?.verdict).toBe("fail")
    expect(summary.tasks).toContain(trial.task)
    expect(fetchMock).not.toHaveBeenCalled()
  })
})
