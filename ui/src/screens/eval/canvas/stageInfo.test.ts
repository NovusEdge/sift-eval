import { expect, it } from "vitest"

import type { ChainCheck } from "../checkResults"
import { stageInfo } from "./stageInfo"

const check = (name: string, required: boolean): ChainCheck => ({
  name,
  layer: "tests",
  type: "command",
  required,
  results: null,
})

const facts = {
  tasks: [],
  configs: [],
  checks: [check("guard", true), check("style", false)],
  trials: null,
  hasCounts: true,
}

it("says where a check runs and whether it is required", () => {
  expect(stageInfo("check style", facts)).toMatchObject({
    title: "style",
    facts: ["Type: command", "Required: no", "Run order: 2 of 2"],
    result: { text: "never ran" },
  })
})

it("has nothing for a check the grader no longer has", () => {
  expect(stageInfo("check gone", facts)).toBeNull()
})
