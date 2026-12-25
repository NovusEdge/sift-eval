import { expect, it } from "vitest"

import { testTrial } from "@/lib/data/testTrial"

import {
  columnLayout,
  configOrder,
  headNames,
  headSubjects,
  NAME_LENGTH,
  SPARE_WIDTH,
} from "./taskTableColumns"

const NAMES = [
  "codex-high",
  "codex-high-isolated",
  "codex-low",
  "codex-low-isolated",
  "gemini-flash",
  "gemini-flash-lite",
  "haiku",
  "haiku-45s",
  "haiku-isolated",
  "haiku-no-login",
  "nebius-deepseek-flash",
  "nebius-deepseek-pro",
  "nebius-glm",
  "nebius-glm-flash",
  "nebius-inkling",
  "nebius-kimi",
  "nebius-muse",
  "nebius-nemotron",
  "nebius-qwen",
  "opencode-deepseek",
  "script-big-file",
  "script-rename",
  "sonnet",
  "sonnet-isolated",
]

it("cuts names to length and never gives two heads the same text", () => {
  const labels = headNames(NAMES)
  expect(new Set(labels).size).toBe(NAMES.length)
  expect(labels.every((label) => label.length <= NAME_LENGTH)).toBe(true)
  expect(labels[NAMES.indexOf("codex-low-isolated")]).toBe("codex-low-iso…")
  expect(labels[NAMES.indexOf("nebius-deepseek-flash")]).toBe("nebius-…-flash")
  expect(labels[NAMES.indexOf("nebius-deepseek-pro")]).toBe("nebius-…ek-pro")
})

it("names a head by its model only where that tells the column from the others", () => {
  const subjects = headSubjects([
    { slug: "nebius-kimi", model: "nebius/moonshot/Kimi-K3.1-Pro" },
    { slug: "codex-low", model: "gpt-6-luna" },
    { slug: "codex-high", model: "openai/gpt-6-luna" },
    { slug: "script-rename", model: null },
    { slug: "haiku", model: "claude-haiku-5-5" },
    { slug: "relay", model: "haiku" },
  ])
  expect(subjects).toEqual([
    "Kimi-K3.1-Pro",
    "codex-low",
    "codex-high",
    "script-rename",
    "claude-haiku-5-5",
    "relay",
  ])
})

it("still tells apart names that differ only in their middle", () => {
  const labels = headNames([
    "aaaaaaaaaa-1-bbbbbbbbbb",
    "aaaaaaaaaa-2-bbbbbbbbbb",
  ])
  expect(labels[0]).not.toBe(labels[1])
  expect(labels.every((label) => label.length <= NAME_LENGTH)).toBe(true)
})

it("orders configs by failures, then missing verdicts, then name", () => {
  const trials = [
    testTrial({ config_slug: "all-passed" }),
    testTrial({ config_slug: "no-verdict", verdict: "ungraded" }),
    testTrial({ config_slug: "one-fail", verdict: "fail" }),
    testTrial({ config_slug: "two-fails", verdict: "fail" }),
    testTrial({ config_slug: "two-fails", verdict: "fail" }),
  ]
  expect(configOrder(trials)).toEqual([
    "two-fails",
    "one-fail",
    "no-verdict",
    "all-passed",
  ])
})

it("never lays out a table wider than its space", () => {
  for (let width = 160; width <= 1600; width++) {
    for (const characters of [3, 5, 7]) {
      const { task, column, count } = columnLayout(width, characters)
      expect(task + count * column + SPARE_WIDTH).toBeLessThanOrEqual(width)
    }
  }
  // The tile of a 1440 and of a 1000 pixel window.
  expect(columnLayout(1078, 5).count).toBe(24)
  expect(columnLayout(638, 5).count).toBe(11)
})
