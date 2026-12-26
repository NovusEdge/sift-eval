import { expect, it } from "vitest"

import { matchRoute, proposalPath, requestPath } from "./route"

it("opens Observations at its own address", () => {
  expect(matchRoute("/observations")).toEqual({ screen: "observations" })
})

it("tells a request's address from a proposal's", () => {
  expect(matchRoute(proposalPath("a b"))).toEqual({
    screen: "proposal",
    id: "a b",
  })
  expect(matchRoute(requestPath("a b"))).toEqual({
    screen: "request",
    id: "a b",
  })
  // One segment is always a proposal, whatever its id.
  expect(matchRoute("/eval/proposals/requests")).toEqual({
    screen: "proposal",
    id: "requests",
  })
})
