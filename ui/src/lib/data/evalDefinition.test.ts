import { expect, it } from "vitest"

import { fixtureTrial, fixtureTrials } from "../fixtures"
import { evalDefinition } from "./evalDefinition"

const [{ task, config_slug, trial_id }] = fixtureTrials({
  task: "add-cli-flag",
})
const detail = fixtureTrial(task, config_slug, trial_id)!

it("reads the checks in run order and the task from a trial", () => {
  const definition = evalDefinition(detail)
  expect(definition.checks).toEqual([
    { name: "no_forbidden_files", type: "diff_guard", required: true },
    { name: "tests_pass", type: "test_truth", required: true },
    { name: "lint_clean", type: "command", required: true },
    { name: "diff_is_minimal", type: "decision_model", required: false },
  ])
  expect(definition.task.name).toBe("add-cli-flag")
  expect(definition.task.prompt).toContain("--dry-run")
  expect(definition.task.tags).toEqual(["feature", "cli"])
})

it("still names the task of an ungraded trial saved without a snapshot", () => {
  const bare = { grade: null, run: { ...detail.run, task_snapshot: {} } }
  expect(evalDefinition({ ...detail, ...bare })).toEqual({
    checks: [],
    task: { name: "add-cli-flag", prompt: "", tags: [] },
  })
})
