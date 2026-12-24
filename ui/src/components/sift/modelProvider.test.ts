import { expect, it } from "vitest"

import { modelParts } from "./modelProvider"

it("takes a known provider off the name, however it is cased or spelled", () => {
  expect(modelParts("anthropic/claude-sonnet-5-5")).toEqual({
    provider: "anthropic",
    mark: "anthropic",
    name: "claude-sonnet-5-5",
  })
  expect(modelParts("Meta-Llama/llama-4/turbo")).toMatchObject({
    mark: "meta",
    name: "llama-4/turbo",
  })
})

it("prints a model in full when its provider has no mark", () => {
  for (const model of ["example/small", "gpt-5", "/odd"]) {
    expect(modelParts(model)).toEqual({
      provider: null,
      mark: null,
      name: model,
    })
  }
})
