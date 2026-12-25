type Maker = {
  name: string
  /** Its file name in `providers/` without the extension. Null when there is no file for it. */
  mark: string | null
  /** The parts of a model id that name the company, lower case. */
  segments: string[]
  /** How the company's own model names start, lower case. */
  families: string[]
  /** A mark for those models in place of the company's. */
  familyMark?: string
}

export const MAKERS: Maker[] = [
  {
    name: "Anthropic",
    mark: "anthropic",
    segments: ["anthropic"],
    families: ["claude"],
    familyMark: "claude",
  },
  {
    name: "Google",
    mark: "google",
    segments: ["google"],
    families: ["gemini"],
    familyMark: "gemini",
  },
  { name: "OpenAI", mark: "openai", segments: ["openai"], families: ["gpt-"] },
  { name: "xAI", mark: "xai", segments: ["xai", "x-ai"], families: ["grok"] },
  {
    name: "DeepSeek",
    mark: "deepseek",
    segments: ["deepseek", "deepseek-ai"],
    families: ["deepseek"],
  },
  {
    name: "Mistral",
    mark: "mistral",
    segments: ["mistral", "mistralai"],
    families: ["mistral"],
  },
  {
    name: "Meta",
    mark: "meta",
    segments: ["meta", "meta-llama", "meta-models"],
    families: ["llama", "muse-"],
  },
  { name: "Qwen", mark: "qwen", segments: ["qwen"], families: ["qwen"] },
  {
    name: "Moonshot AI",
    mark: "kimi",
    segments: ["moonshot", "moonshotai"],
    families: ["kimi"],
  },
  {
    name: "Z.ai",
    mark: "zai",
    segments: ["z-ai", "zai-org", "zhipu", "zhipuai"],
    families: ["glm-"],
  },
  {
    name: "NVIDIA",
    mark: "nvidia",
    segments: ["nvidia"],
    families: ["nemotron"],
  },
  {
    name: "Thinking Machines",
    mark: null,
    segments: ["thinkingmachines"],
    families: [],
  },
]

/** An agent program, as sift records it, to the mark it is shown with. */
const PROGRAM_MARK_OF: Record<string, string> = {
  claude: "claude",
  codex: "openai",
  gemini: "gemini",
}

/** Programs that run any maker's models. Where the model is known, its maker says more. */
const MARK_WITHOUT_MODEL: Record<string, string> = { opencode: "opencode" }

/** The file name, without the extension, of a program's own mark, when it is shown with one. */
export function programMark(
  program: string,
  model?: string | null
): string | null {
  const name = program.toLowerCase()
  return (
    PROGRAM_MARK_OF[name] ?? (model ? null : (MARK_WITHOUT_MODEL[name] ?? null))
  )
}

/** The services a model is run through that have a mark, by the first part of a model id. */
export const HOSTS: Record<string, { label: string; mark: string }> = {
  nebius: { label: "Nebius", mark: "nebius" },
  opencode: { label: "opencode", mark: "opencode" },
  openrouter: { label: "OpenRouter", mark: "openrouter" },
}

export type ModelParts = {
  /** The company that made the model, when the id tells. */
  maker: string | null
  /** Its mark's file name without the extension. */
  mark: string | null
  /** What is printed: the id's last part. */
  name: string
  /**
   * The service it was run through: an id's first part, when it is a known host or a maker's
   * part comes between it and the name.
   */
  host: { label: string; mark: string | null } | null
}

/** The parts of a model written as `name`, `maker/name`, `host/name` or `host/maker/name`. */
export function modelParts(model: string): ModelParts {
  const segments = model.toLowerCase().split("/")
  const own = segments[segments.length - 1]
  const byName = MAKERS.find(({ families }) =>
    families.some((family) => own.startsWith(family))
  )
  // The part nearest the name is the likeliest to be the maker: earlier ones are hosts.
  const bySegment = segments
    .slice(0, -1)
    .reverse()
    .map((segment) => MAKERS.find((row) => row.segments.includes(segment)))
    .find((row) => row !== undefined)
  // The model's own name first, because a host's part can be a maker's (`openai/deepseek-v4`).
  const maker = byName ?? bySegment
  const mark = byName?.familyMark ?? maker?.mark ?? null

  const written = model.split("/")
  const isHosted =
    segments[0] !== "" &&
    (segments.length > 2 ||
      (segments.length === 2 && Object.hasOwn(HOSTS, segments[0])))
  return {
    maker: maker?.name ?? null,
    mark,
    name: written[written.length - 1],
    host: isHosted
      ? (HOSTS[segments[0]] ?? { label: written[0], mark: null })
      : null,
  }
}

/** The hover text of a printed model: the id as recorded, and a maker that no mark names. */
export function modelTitle(model: string): string {
  const { maker, mark } = modelParts(model)
  return maker && !mark ? `${model} (${maker})` : model
}
