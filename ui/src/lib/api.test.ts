import { afterEach, describe, expect, it, vi } from "vitest"

import {
  fetchDefinition,
  fetchEvidence,
  fetchSummary,
  fetchTrials,
  fetchUndecided,
  saveDecision,
} from "./api"

function serverAnswers(response: Response) {
  const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(response)
  vi.stubGlobal("location", { search: "", pathname: "/e/shop" })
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

  it("posts a decision as JSON and keeps the code of a refusal", async () => {
    const body = { error: "Refused", code: "remote_writes_off" }
    const fetchMock = serverAnswers(Response.json(body, { status: 403 }))
    const decision = { behaviour: "tool:Bash", check: "tests_pass" }

    await expect(saveDecision(decision)).rejects.toMatchObject({
      name: "ApiError",
      code: "remote_writes_off",
    })

    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe("/api/evals/shop/decisions")
    expect(init).toMatchObject({
      method: "POST",
      headers: { "Content-Type": "application/json" },
    })
    expect(JSON.parse(init?.body as string)).toEqual(decision)
  })

  it("keeps the trailing space of a behaviour's name", async () => {
    const fetchMock = serverAnswers(Response.json({}))
    await fetchEvidence("t", "file:src/b.py ", {})
    expect(fetchMock.mock.calls[0][0]).toBe(
      "/api/evals/shop/undecided/evidence?task=t&behaviour=file%3Asrc%2Fb.py+"
    )
  })

  it("limits the undecided routes to a time range", async () => {
    const fetchMock = serverAnswers(Response.json({}))
    const range = {
      since: "2026-12-10T00:00:00Z",
      until: "2026-12-12T00:00:00Z",
    }
    await fetchUndecided(range)
    fetchMock.mockResolvedValue(Response.json({}))
    await fetchEvidence("t", "tool:Bash", range)

    for (const [url] of fetchMock.mock.calls) {
      const sent = new URL(url as string, "http://sift").searchParams
      expect(sent.get("since")).toBe(range.since)
      expect(sent.get("until")).toBe(range.until)
    }
  })

  it("sends only the filters that are set, a config as an exact slug", async () => {
    const listed = [{ trial_id: "a" }]
    const fetchMock = serverAnswers(Response.json({ trials: listed }))
    const sent = { config: "default@gpt x", task: "", verdict: "fail" } as const
    await expect(fetchTrials(sent)).resolves.toEqual(listed)
    expect(fetchMock.mock.calls[0][0]).toBe(
      "/api/evals/shop/trials?config_slug=default%40gpt+x&verdict=fail"
    )
  })
})
