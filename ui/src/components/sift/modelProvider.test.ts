import { expect, it } from "vitest"

import {
  HOSTS,
  MAKERS,
  modelParts,
  modelTitle,
  programMark,
} from "./modelProvider"

const FILES = Object.keys(import.meta.glob("./providers/*.svg"))

// Id, printed name, maker, its mark, host.
it.each([
  ["claude-haiku-5-5", "claude-haiku-5-5", "Anthropic", "claude", null],
  ["gpt-6-luna", "gpt-6-luna", "OpenAI", "openai", null],
  ["nebius/Qwen/Qwen3.8-27B", "Qwen3.8-27B", "Qwen", "qwen", "Nebius"],
  [
    "nebius/thinkingmachines/Inkling-2-Small",
    "Inkling-2-Small",
    "Thinking Machines",
    null,
    "Nebius",
  ],
  [
    "opencode/deepseek-v4.1-flash-free",
    "deepseek-v4.1-flash-free",
    "DeepSeek",
    "deepseek",
    "opencode",
  ],
  // A maker's part that is not the maker, or no host at all.
  ["openai/deepseek-v4", "deepseek-v4", "DeepSeek", "deepseek", null],
  ["google/zai-org/glm-5", "glm-5", "Z.ai", "zai", "google"],
  ["z-ai/glm-5.4", "glm-5.4", "Z.ai", "zai", null],
  ["cohere/command-a", "command-a", null, null, null],
])("splits %s", (model, name, maker, mark, host) => {
  const parts = modelParts(model)
  expect(parts).toMatchObject({ name, maker, mark })
  expect(parts.host?.label ?? null).toBe(host)
})

it("names a host without a mark, so that it can still be shown", () => {
  expect(modelParts("Example/acme/small")).toEqual({
    maker: null,
    mark: null,
    name: "small",
    host: { label: "Example", mark: null },
  })
  expect(modelParts("Example/small").host).toBeNull()
})

it("keeps the maker's name in the hover text where no mark carries it", () => {
  expect(modelTitle("nebius/thinkingmachines/Inkling-2-Small")).toBe(
    "nebius/thinkingmachines/Inkling-2-Small (Thinking Machines)"
  )
  expect(modelTitle("nebius/zai-org/GLM-5.4")).toBe("nebius/zai-org/GLM-5.4")
})

it("keeps the company's mark for its other models", () => {
  expect(modelParts("google/gemma-4").mark).toBe("google")
  expect(modelParts("anthropic/other").mark).toBe("anthropic")
})

it("shows opencode by its model's maker where the model is known", () => {
  expect(programMark("opencode")).toBe("opencode")
  expect(programMark("opencode", "nebius/zai-org/GLM-5.4")).toBeNull()
  expect(programMark("codex", "gpt-6-luna")).toBe("openai")
})

it("has a file for every mark it names", () => {
  const marks = [
    ...["claude", "codex", "gemini", "opencode"].map((name) =>
      programMark(name)
    ),
    ...Object.values(HOSTS).map((host) => host.mark),
    ...MAKERS.flatMap(({ mark, familyMark }) => [mark, familyMark]),
  ].filter((mark) => mark !== null && mark !== undefined)
  for (const mark of marks) {
    const found = FILES.filter((file) =>
      [`${mark}.svg`, `${mark}-color.svg`].some((name) =>
        file.endsWith(`/${name}`)
      )
    )
    expect(found, String(mark)).toHaveLength(1)
  }
})
