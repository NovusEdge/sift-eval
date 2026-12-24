# Provider marks

The SVG files here are copied unchanged from `@lobehub/icons-static-svg` 1.107.0
(<https://github.com/lobehub/lobe-icons>), Copyright © 2023 LobeHub, MIT licensed.

Each file is the package's `icons/` file of the same name. A `-color` file is the
package's version in the brand's colours. The others are marks whose brand form is
one dark shape, and they are drawn in the text's colour. Kimi's is one of them,
with its blue dot (#1783FF, from the package's `kimi-color.svg`) painted by
`ModelName.tsx`.

| File                 | Mark of                                  |
| -------------------- | ---------------------------------------- |
| `anthropic.svg`      | Anthropic                                |
| `claude-color.svg`   | Claude (Anthropic's models and `claude`) |
| `deepseek-color.svg` | DeepSeek                                 |
| `gemini-color.svg`   | Gemini (Google's models and `gemini`)    |
| `google-color.svg`   | Google                                   |
| `kimi.svg`           | Kimi (Moonshot AI)                       |
| `meta-color.svg`     | Meta                                     |
| `mistral-color.svg`  | Mistral                                  |
| `nvidia-color.svg`   | NVIDIA                                   |
| `openai.svg`         | OpenAI                                   |
| `qwen-color.svg`     | Qwen                                     |
| `xai.svg`            | xAI                                      |
| `zai.svg`            | Z.ai (GLM)                               |
| `nebius.svg`         | Nebius, as a host a model is run through |
| `opencode.svg`       | opencode, as a host                      |
| `openrouter.svg`     | OpenRouter, as a host                    |

The package has no mark for Thinking Machines, so their models show none.

Each mark is its owner's trademark. sift shows one only to say who made a
model or an agent program. Some owners ask for permission before their logo is
used; to drop a mark, delete its file and set its `mark` in `modelProvider.ts`
to null (or remove its `familyMark` line).
