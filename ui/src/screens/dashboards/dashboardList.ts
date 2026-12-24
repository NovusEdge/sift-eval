import { coveredConfigs, NO_SCOPE, type Scope } from "./scope"
import type { TemplateChoice } from "./templates"

/** Which configs a dashboard is about, as its row says it. */
export function coverageText(
  scope: Scope | undefined,
  configs: readonly string[]
): string {
  if (!scope) return "every config"
  const covered = coveredConfigs(scope, configs)
  const count = `${covered.length} of ${configs.length} configs`
  // With neither a text nor an added config, naming all that remain would fill the row.
  const named =
    scope.match.trim() ||
    scope.included.filter((config) => covered.includes(config)).join(", ")
  return named ? `${count}: ${named}` : count
}

/** Why a new dashboard cannot be created yet, or null where it can. */
export function createBlocker(
  choice: TemplateChoice,
  name: string,
  configs: readonly string[]
): string | null {
  if (choice.template === "family") {
    const match = choice.match.trim()
    // A scope of commas alone has no term, and so would cover every config.
    if (!match.replaceAll(",", "").trim()) return "Type part of a config name"
    if (coveredConfigs({ ...NO_SCOPE, match }, configs).length === 0) {
      return `No config name contains "${match}"`
    }
  }
  if (choice.template === "head-to-head") {
    const [first, second] = choice.configs
    if (first === second) return "Pick two different configs"
  }
  if (choice.template === "one-config" && !choice.config) return "Pick a config"
  return name.trim() ? null : "Type a name"
}
