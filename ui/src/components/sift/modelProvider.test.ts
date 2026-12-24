import { expect, it } from "vitest"

import { modelParts, modelTitle, programMark } from "./modelProvider"

const FILES = Object.keys(import.meta.glob("./providers/*.svg"))

// Id, printed name, maker, its mark, host. First, every model id of the real eval on 2026-12-24.
it.each([
  ["claude-haiku-5-5", "claude-haiku-5-5", "Anthropic", "claude", null],
  ["claude-sonnet-5-6", "claude-sonnet-5-6", "Anthropic", "claude", null],
  ["gemini-3.5-flash-lite", "gemini-3.5-flash-lite", "Google", "gemini", null],
  ["gemini-3.8-flash", "gemini-3.8-flash", "Google", "gemini", null],
  ["gpt-6-luna", "gpt-6-luna", "OpenAI", "openai", null],
  ["nebius/Qwen/Qwen3.8-27B", "Qwen3.8-27B", "Qwen", "qwen", "Nebius"],
  [
    "nebius/deepseek-ai/DeepSeek-V4-Pro-0813",
    "DeepSeek-V4-Pro-0813",
    "DeepSeek",
    "deepseek",
    "Nebius",
  ],
  [
    "nebius/deepseek-ai/DeepSeek-V4.1-Flash-1017",
    "DeepSeek-V4.1-Flash-1017",
    "DeepSeek",
    "deepseek",
    "Nebius",
  ],
  [
    "nebius/meta-models/muse-spark-open",
    "muse-spark-open",
    "Meta",
    "meta",
    "Nebius",
  ],
  [
    "nebius/moonshotai/Kimi-K3.1-Pro",
    "Kimi-K3.1-Pro",
    "Moonshot AI",
    "kimi",
    "Nebius",
  ],
  [
    "nebius/nvidia/Nemotron-3_5-Lightning",
    "Nemotron-3_5-Lightning",
    "NVIDIA",
    "nvidia",
    "Nebius",
  ],
  [
    "nebius/thinkingmachines/Inkling-2-Small",
    "Inkling-2-Small",
    "Thinking Machines",
    null,
    "Nebius",
  ],
  ["nebius/zai-org/GLM-5.3-Flash", "GLM-5.3-Flash", "Z.ai", "zai", "Nebius"],
  ["nebius/zai-org/GLM-5.4", "GLM-5.4", "Z.ai", "zai", "Nebius"],
  [
    "opencode/deepseek-v4.1-flash-free",
    "deepseek-v4.1-flash-free",
    "DeepSeek",
    "deepseek",
    "opencode",
  ],
  // Not from the real eval: a maker's part that is not the maker, or no host at all.
  ["openai/deepseek-v4", "deepseek-v4", "DeepSeek", "deepseek", null],
  ["google/zai-org/glm-5", "glm-5", "Z.ai", "zai", "google"],
  ["z-ai/glm-5.4", "glm-5.4", "Z.ai", "zai", null],
  ["cohere/command-a", "command-a", null, null, null],
  ["microsoft/phi-4", "phi-4", null, null, null],
  [
    "nvidia/deepseek-ai/deepseek-v4",
    "deepseek-v4",
    "DeepSeek",
    "deepseek",
    "nvidia",
  ],
])("splits %s", (model, name, maker, mark, host) => {
  const parts = modelParts(model)
  expect(parts).toMatchObject({ name, maker, mark })
  expect(parts.host?.label ?? null).toBe(host)
})

it("takes a maker's part for a maker, not a host", () => {
  expect(modelParts("Meta-Llama/llama-4").host).toBeNull()
  expect(modelParts("openrouter/anthropic/claude-haiku-5-5")).toMatchObject({
    name: "claude-haiku-5-5",
    mark: "claude",
    host: { label: "OpenRouter", mark: "openrouter" },
  })
})

it("names a host without a mark, so that it can still be shown", () => {
  expect(modelParts("Example/acme/small")).toEqual({
    maker: null,
    mark: null,
    name: "small",
    host: { label: "Example", mark: null },
  })
  expect(modelParts("Example/small").host).toBeNull()
  expect(modelParts("/odd").host).toBeNull()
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

it("has a file for every mark it names", () => {
  const marks = [
    ...["claude", "codex", "gemini"].map(programMark),
    ...["nebius", "opencode", "openrouter"].map(
      (host) => modelParts(`${host}/x`).host?.mark
    ),
    ...[
      "anthropic/x",
      "claude-x",
      "google/x",
      "gemini-x",
      "openai/x",
      "xai/x",
      "deepseek/x",
      "mistral/x",
      "meta/x",
      "qwen/x",
      "moonshot/x",
      "zhipu/x",
      "nvidia/x",
    ].map((model) => modelParts(model).mark),
  ]
  for (const mark of marks) {
    const found = FILES.filter((file) =>
      [`${mark}.svg`, `${mark}-color.svg`].some((name) =>
        file.endsWith(`/${name}`)
      )
    )
    expect(found, String(mark)).toHaveLength(1)
  }
})
