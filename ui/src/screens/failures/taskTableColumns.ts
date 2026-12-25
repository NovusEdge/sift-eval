import { modelParts } from "@/components/sift/modelProvider"
import type { TrialListItem } from "@/lib/api"

/** The most characters that a column head prints, the ellipsis included. */
export const NAME_LENGTH = 14

/**
 * What each column's head names: the config's model, or the config itself where the model is not
 * known or would not tell it from another column. Two configs of one model both take their own
 * names, and so does a config whose model is written like another config's name.
 */
export function headSubjects(
  configs: readonly { slug: string; model: string | null }[]
): string[] {
  const models = configs.map(({ model }) =>
    model ? modelParts(model).name : null
  )
  const isAlone = (name: string, own: number) =>
    configs.every(
      ({ slug }, at) => at === own || (models[at] !== name && slug !== name)
    )
  return configs.map(({ slug }, at) => {
    const name = models[at]
    return name !== null && isAlone(name, at) ? name : slug
  })
}

/**
 * The text of each name's column head. A long name is cut at its end. Names that would then read
 * the same are cut in the middle, or failing that around the part where they differ.
 */
export function headNames(
  names: readonly string[],
  length = NAME_LENGTH
): string[] {
  const labels = names.map((name) =>
    name.length > length ? `${name.slice(0, length - 1)}…` : name
  )
  for (const shared of new Set(labels)) {
    const group = labels.flatMap((label, at) => (label === shared ? [at] : []))
    if (group.length < 2) continue
    const taken = new Set(labels.filter((label) => label !== shared))
    const cut = otherCuts(length).find((candidate) => {
      const next = group.map((at) => candidate(names[at]))
      return (
        new Set(next).size === next.length &&
        next.every((label) => !taken.has(label))
      )
    })
    for (const at of group) labels[at] = cut ? cut(names[at]) : names[at]
  }
  return labels
}

/** Ways to cut a name to `length` other than at its end, the preferred first. */
function otherCuts(length: number): ((name: string) => string)[] {
  const balanced = Math.floor((length - 1) / 2)
  const tails = Array.from({ length: length - 2 }, (_, at) => at + 1).sort(
    (a, b) => Math.abs(a - balanced) - Math.abs(b - balanced)
  )
  const middles = tails.map(
    (tail) => (name: string) =>
      `${name.slice(0, length - 1 - tail)}…${name.slice(-tail)}`
  )
  // Past 64 characters a name keeps only the cuts above.
  const windows = Array.from(
    { length: 64 },
    (_, at) => (name: string) => `…${name.slice(at + 1, at + length - 1)}…`
  )
  return [...middles, ...windows]
}

/** Configs with the most failed trials first, then those with other trials that did not pass. */
export function configOrder(trials: readonly TrialListItem[]): string[] {
  const counts = new Map<string, { failed: number; notPassed: number }>()
  for (const { config_slug, verdict } of trials) {
    const own = counts.get(config_slug) ?? { failed: 0, notPassed: 0 }
    if (verdict === "fail") own.failed += 1
    if (verdict !== "pass") own.notPassed += 1
    counts.set(config_slug, own)
  }
  return [...counts]
    .sort(
      ([a, first], [b, second]) =>
        second.failed - first.failed ||
        second.notPassed - first.notPassed ||
        a.localeCompare(b)
    )
    .map(([config]) => config)
}

const TASK_WIDTH = 176
const TASK_MIN_WIDTH = 64
const COLUMN_WIDTH = 36
/** The width of one character of a cell. */
const CHARACTER_WIDTH = 7.2
/** The room right of the last column that its slanted name leans into. */
export const SPARE_WIDTH = 36

/**
 * The pixel widths of the columns and how many configs fit beside the task column, so that the
 * table is never wider than `width`. `characters` is the length of the longest cell.
 */
export function columnLayout(width: number, characters: number) {
  const column = Math.max(COLUMN_WIDTH, Math.ceil(characters * CHARACTER_WIDTH))
  const task = Math.min(
    TASK_WIDTH,
    Math.max(TASK_MIN_WIDTH, width - SPARE_WIDTH - column)
  )
  const count = Math.max(1, Math.floor((width - task - SPARE_WIDTH) / column))
  return { task, column, count }
}
