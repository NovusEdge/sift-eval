import { afterEach, describe, expect, it, vi } from "vitest"

import { fetchDefinition, fetchSummary, fetchTrial, fetchTrials } from "./api"

function serverAnswers(response: Response) {
  const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(response)
  vi.stubGlobal("location", { search: "" })
  vi.stubGlobal("fetch", fetchMock)
  return fetchMock
}

afterEach(() => vi.unstubAllGlobals())

describe("requests to the server", () => {
  it("throws the server's own error message and code", async () => {
    const body = { error: "No eval named 'x'", code: "eval_not_found" }
    serverAnswers(Response.json(body, { status: 404 }))
    await expect(fetchDefinition("x")).rejects.toMatchObject({
      name: "ApiError",
      status: 404,
      message: "No eval named 'x'",
      code: "eval_not_found",
    })
  })

  it("asks for a definition by the eval's encoded name", async () => {
    const fetchMock = serverAnswers(Response.json({}))
    await fetchDefinition("my eval/v2")
    expect(fetchMock.mock.calls[0][0]).toBe(
      "/api/evals/my%20eval%2Fv2/definition"
    )
  })

  it("asks for the summary of a named grader", async () => {
    const fetchMock = serverAnswers(Response.json({}))
    await fetchSummary({ batch: "b1", grader: "strict" })
    expect(fetchMock.mock.calls[0][0]).toBe(
      "/api/summary?batch=b1&grader=strict"
    )
  })

  it("still throws an ApiError when the error body is not JSON", async () => {
    serverAnswers(new Response("", { status: 500 }))
    await expect(fetchSummary()).rejects.toMatchObject({
      name: "ApiError",
      status: 500,
      code: null,
    })
  })

  it("says how to start sift when a proxy or nothing answers", async () => {
    const howToStart = expect.stringContaining("sift serve <eval>")
    for (const status of [502, 503, 504]) {
      serverAnswers(new Response("", { status }))
      await expect(fetchSummary()).rejects.toMatchObject({
        status,
        message: howToStart,
      })
    }
    serverAnswers(new Response()).mockRejectedValue(
      new TypeError("Failed to fetch")
    )
    await expect(fetchSummary()).rejects.toThrow("sift serve <eval>")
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
    const definition = await fetchDefinition(summary.suite)

    expect(detail.grade?.verdict).toBe("fail")
    expect(summary.tasks).toContain(trial.task)
    expect(definition.configs).toContain(trial.config)
    expect(fetchMock).not.toHaveBeenCalled()
    await expect(fetchDefinition("another-eval")).rejects.toMatchObject({
      code: "eval_not_found",
    })
  })
})
