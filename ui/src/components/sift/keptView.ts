import type { CardView } from "@/lib/cardViews"

import { COST_FORMS, type CostForm } from "./charts/costForms"
import { PASS_RATE_FORMS, type PassRateForm } from "./charts/passRateForms"
import { TIME_RANGES } from "./charts/timeRange"

/** A card's kept view: what is stored, and what the collapsed card draws of it. */
export type KeptCard = {
  stored: CardView
  shown: CardView
  save: (view: CardView) => void
}

function isSameConfigs(a: string[] | undefined, b: string[] | undefined) {
  if (!a || !b) return a === b
  return a.length === b.length && a.every((config) => b.includes(config))
}

/** The view with what equals the default left out, so that two views compare by field. */
export function viewOf(
  { form, configs, range }: CardView,
  defaultConfigs: string[]
): CardView {
  return {
    form,
    configs:
      configs && !isSameConfigs(configs, defaultConfigs) ? configs : undefined,
    range: range === "all" ? undefined : range,
  }
}

/**
 * What a card draws of its kept view. `available` are the configs under the page's filters:
 * a kept one that is not among them is skipped, and with none left the default is drawn.
 */
export function shownView(
  kept: CardView,
  available: string[],
  defaultConfigs: string[]
): { view: CardView; isMissing: boolean } {
  const present = kept.configs?.filter((config) => available.includes(config))
  const isMissing = present?.length === 0
  const configs = isMissing ? undefined : present
  return { view: viewOf({ ...kept, configs }, defaultConfigs), isMissing }
}

export function isSameView(a: CardView, b: CardView) {
  return (
    a.form === b.form &&
    a.range === b.range &&
    isSameConfigs(a.configs, b.configs)
  )
}

/**
 * What to store for the view in the dialog. A field the person left as the card shows it keeps
 * its stored value, so that a kept config hidden by a filter is not dropped.
 */
export function viewToKeep(
  { stored, shown }: Pick<KeptCard, "stored" | "shown">,
  current: CardView
): CardView {
  return {
    form: current.form === shown.form ? stored.form : current.form,
    configs: isSameConfigs(current.configs, shown.configs)
      ? stored.configs
      : current.configs,
    range: current.range === shown.range ? stored.range : current.range,
  }
}

/** The words of a card's mark, or null when the card shows the default. */
export function describeView(
  shown: CardView,
  isMissing: boolean,
  openingForm?: PassRateForm | CostForm
): string | null {
  const count = shown.configs?.length
  const range = TIME_RANGES.find(({ id }) => id === shown.range)
  const form = [...PASS_RATE_FORMS, ...COST_FORMS].find(
    ({ id }) => id === shown.form
  )
  const parts = [
    form && form.id !== openingForm && form.text,
    count !== undefined && `${count} ${count === 1 ? "config" : "configs"}`,
    range?.label.toLowerCase(),
    isMissing && "the kept configs are not under these filters",
  ].filter(Boolean)
  return parts.length > 0 ? `Kept view: ${parts.join(", ")}` : null
}
