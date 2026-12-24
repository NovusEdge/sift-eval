import { afterEach, describe, expect, it, vi } from "vitest"

import {
  fetchDefinition,
  fetchEvidence,
  fetchSummary,
  fetchTrial,
  fetchTrials,
  fetchUndecided,
  saveDecision,
} from "./api"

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

  it("posts a decision as JSON and keeps the code of a refusal", async () => {
    const body = { error: "Refused", code: "remote_writes_off" }
    const fetchMock = serverAnswers(Response.json(body, { status: 403 }))
    const decision = { behaviour: "tool:Bash", check: "tests_pass" }

    await expect(saveDecision(decision)).rejects.toMatchObject({
      name: "ApiError",
      code: "remote_writes_off",
    })

    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe("/api/decisions")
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
      "/api/undecided/evidence?task=t&behaviour=file%3Asrc%2Fb.py+"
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
    const fetchMock = serverAnswers(Response.json([]))
    await fetchTrials({ config: "default@gpt x", task: "", verdict: "fail" })
    expect(fetchMock.mock.calls[0][0]).toBe(
      "/api/trials?config_slug=default%40gpt+x&verdict=fail"
    )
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
