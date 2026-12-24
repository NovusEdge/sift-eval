/** A provider prefix, as an agent or OpenRouter writes it, to its file in `providers/`. */
const MARK_OF: Record<string, string> = {
  anthropic: "anthropic",
  openai: "openai",
  google: "google",
  xai: "xai",
  "x-ai": "xai",
  deepseek: "deepseek",
  mistral: "mistral",
  mistralai: "mistral",
  meta: "meta",
  "meta-llama": "meta",
  qwen: "qwen",
  moonshot: "moonshot",
  moonshotai: "moonshot",
  zhipu: "zhipu",
  zhipuai: "zhipu",
}

export type ModelParts = {
  /** The provider as written, when there is a mark for it. */
  provider: string | null
  /** Its mark's file name without the extension. */
  mark: string | null
  /** What is left to print: the whole text when the provider has no mark. */
  name: string
}

/** Splits `provider/name`. A provider without a mark stays in the name. */
export function modelParts(model: string): ModelParts {
  const slash = model.indexOf("/")
  const provider = model.slice(0, Math.max(slash, 0))
  const mark = MARK_OF[provider.toLowerCase()]
  if (!mark) return { provider: null, mark: null, name: model }
  return { provider, mark, name: model.slice(slash + 1) }
}
