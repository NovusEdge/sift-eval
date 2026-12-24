/*
 * Prune switches: every block of the UI has a name, and a development-only panel can hide any of
 * them, to try a leaner UI before deleting anything. To remove the mechanism, delete this file,
 * PrunePanel.tsx, their uses and the `data-block` attributes.
 */
import { useMemo, useSyncExternalStore } from "react"

import { textStore } from "./settings"

type Block = {
  name: string
  group: string
  label: string
  isSuggestedOff: boolean
}

const block = <Name extends string>(
  group: string,
  name: Name,
  label: string,
  suggestion?: "off"
) => ({ name, group, label, isSuggestedOff: suggestion === "off" })

// The calls are marked pure so that a production build, which never reads the list, drops it.
export const PRUNE_BLOCKS = /* @__PURE__ */ (() =>
  [
    block("Shell", "shell.moon", "Turning moon beside the eval name"),
    block("Shell", "shell.star", "Star on GitHub row", "off"),
    block("Shell", "shell.mode-switch", "Light / dark mode row", "off"),
    block("Shell", "nav.agents", "Agents link", "off"),
    block("Shell", "nav.experiments", "Experiments link"),
    block("Shell", "nav.dashboards", "Dashboards link"),
    block("Shell", "filters.experiment", "Experiment filter"),
    block("Shell", "filters.batch", "Batch filter"),
    block("Shell", "filters.agent", "Agent filter", "off"),
    block("Shell", "filters.config", "Config filter"),
    block("Shell", "filters.task", "Task filter"),
    block("Shell", "filters.dates", "Date range filter", "off"),

    block("Overview", "overview.trend", "Pass rate chart tile", "off"),
    block("Overview", "overview.table.agent-model", "Column: agent, model"),
    block("Overview", "overview.table.could-be", "Column: could be"),
    block("Overview", "overview.table.last-batch", "Column: last batch"),
    block(
      "Overview",
      "overview.table.passed-failed",
      "Column: passed · failed"
    ),
    block("Overview", "overview.table.cost", "Column: cost"),
    block("Overview", "overview.table.trials", "Column: trials", "off"),
    block("Overview", "overview.table.tasks", "Column: tasks, and its key"),
    block("Overview", "overview.cost-scatter", "Pass rate against cost tile"),

    block("Config dialog", "config.outcome-bars", "Outcome bars", "off"),
    block("Config dialog", "config.trend", "Pass rate by batch chart"),
    block("Config dialog", "config.radar", "By task radar", "off"),
    block("Config dialog", "config.tasks", "Trials per task"),
    block("Config dialog", "config.agents", "Agents list"),
    block("Config dialog", "config.open-in-agents", "Open in Agents", "off"),
    block("Config dialog", "config.open-in-experiments", "Open in Experiments"),

    block("Chart dialogs", "dialog.range-buttons", "7d 30d 90d all", "off"),
    block("Chart dialogs", "passrate.form.lines", "Pass rate as lines"),
    block(
      "Chart dialogs",
      "passrate.form.failures",
      "Pass rate as failures",
      "off"
    ),
    block("Chart dialogs", "passrate.form.trials", "Pass rate as trials"),
    block("Chart dialogs", "bycheck.expand", "By check expand button", "off"),

    block("Failures and trial", "failures.findings", "Findings tile"),
    block("Failures and trial", "failures.by-task", "By task table"),
    block("Failures and trial", "failures.by-check", "By check tile"),
    block(
      "Failures and trial",
      "failures.consistency",
      "Consistency tile",
      "off"
    ),
    block("Failures and trial", "trial.meta", "Agent, model, batch rows"),
    block("Failures and trial", "trial.steps-strip", "Steps strip"),

    block("Eval", "eval.lifecycle", "Lifecycle canvas"),
    block("Eval", "eval.lifecycle.pill", "Behaviours no check reads", "off"),
    block("Eval", "eval.lifecycle.check-bars", "Bars in check boxes", "off"),
    block("Eval", "blind.progress", "Decided figure and bar", "off"),
    block("Eval", "blind.pattern-box", "Pattern box"),
    block("Eval", "blind.row.split-bars", "Grading bars in rows", "off"),

    block(
      "Shared parts",
      "split.undecided-zero",
      "Undecided bar at zero",
      "off"
    ),
    block("Shared parts", "agents.avatar", "Agents: avatar", "off"),
    block("Shared parts", "agents.id", "Agents: id and copy button", "off"),
    block("Shared parts", "settings.currency", "Settings: currency", "off"),
    block("Shared parts", "settings.theme", "Settings: theme"),
  ] as const satisfies readonly Block[])()

export type BlockName = (typeof PRUNE_BLOCKS)[number]["name"]

/** Where hiding one block leaves an empty slot that one rule lets a neighbour take. */
const FILL_RULES: Partial<Record<BlockName, string>> = {
  "failures.consistency": `[data-block="failures.by-check"]{grid-column:1/-1}`,
  "failures.by-check": `[data-block="failures.consistency"]{grid-column:1/-1}`,
  // The dashed line to the pill is React Flow's, apart from the pill's node.
  "eval.lifecycle.pill": `.react-flow__edge[data-id="run blind spots"]{display:none}`,
  // The fold pads the box around its preview.
  "trial.steps-strip": `div:has(>[data-block="trial.steps-strip"]){display:none}`,
  "agents.id": `[data-block="agents.id"]+*{margin-left:auto}`,
  // Its row holds nothing else and has a fixed height.
  "overview.cost-scatter": `div:has(>[data-block="overview.cost-scatter"]){display:none}`,
}

/**
 * Whether pointing mode can leave a bar where the block was. A bar cannot stand in a table
 * column, in a box of a few pixels, in every row of a list, or where a neighbour has taken
 * the room. A filter that is in use carries no name, so a hidden one has nowhere to say so.
 */
function canLeaveBar(name: BlockName) {
  const isTooTight = [
    "shell.moon",
    "bycheck.expand",
    "agents.avatar",
    "split.undecided-zero",
    "blind.row.split-bars",
  ].includes(name)
  // Columns, filters and the controls in a header, where a bar pushes the title out.
  const isInARow =
    /^(overview\.table|filters|passrate\.form|dialog\.range)/.test(name)
  return !isTooTight && !isInARow && !(name in FILL_RULES)
}

/** The block collapsed to a line that a click brings it back from. */
function barRules(name: BlockName) {
  const at = `[data-block="${name}"]`
  const { label } = PRUNE_BLOCKS.find((each) => each.name === name)!
  const words = JSON.stringify(`hidden: ${label}, click to bring back`)
  return [
    // A font size of 0 hides the text that is not in an element of its own.
    `${at}{display:block!important;height:auto!important;min-height:0!important;flex:none!important;padding:0!important;border:0!important;background:none!important;font-size:0!important;cursor:pointer}`,
    `${at}>*{display:none!important}`,
    `${at}::before{content:${words};display:block;padding:2px 8px;border:1px dashed var(--color-muted);border-radius:4px;color:var(--color-muted);font:12px/1.4 var(--font-mono);white-space:normal}`,
  ]
}

export function styleText(
  hidden: ReadonlySet<BlockName>,
  isPointing = false
): string {
  return [...hidden]
    .flatMap((name) =>
      isPointing && canLeaveBar(name)
        ? barRules(name)
        : [
            `[data-block="${name}"]{display:none!important}`,
            FILL_RULES[name] ?? [],
          ]
    )
    .flat()
    .join("\n")
}

/** The storage can hold anything: whatever is not a list of known names hides nothing. */
export function parseHidden(stored: string | null): Set<BlockName> {
  let saved: unknown
  try {
    saved = JSON.parse(stored ?? "[]")
  } catch {
    saved = []
  }
  const names = Array.isArray(saved) ? saved : []
  return new Set(
    PRUNE_BLOCKS.map(({ name }) => name).filter((name) => names.includes(name))
  )
}

export function suggestedHidden(): BlockName[] {
  return PRUNE_BLOCKS.filter((each) => each.isSuggestedOff).map(
    ({ name }) => name
  )
}

const store = /* @__PURE__ */ textStore("sift.prune.hidden", () => localStorage)

export function setHidden(names: Iterable<BlockName>) {
  const text = JSON.stringify([...names])
  store.write(text)
  // The browser sends this event to other tabs only.
  window.dispatchEvent(new StorageEvent("storage"))
}

export function useHidden(): Set<BlockName> {
  const stored = useSyncExternalStore(subscribe, store.read)
  return useMemo(() => parseHidden(stored), [stored])
}

/** For the few blocks that need more than hiding. Always false in a production build. */
export function useIsHidden(name: BlockName): boolean {
  return useSyncExternalStore(
    subscribe,
    () => import.meta.env.DEV && parseHidden(store.read()).has(name)
  )
}

function subscribe(onChange: () => void) {
  window.addEventListener("storage", onChange)
  return () => window.removeEventListener("storage", onChange)
}

/** Set while blocks are hidden by pointing, when hidden ones leave a bar. */
let isPointing = false

export function setPointing(next: boolean) {
  isPointing = next
  syncStyle()
}

function syncStyle() {
  const id = "prune-style"
  let style = document.getElementById(id)
  if (!style) {
    style = document.head.appendChild(document.createElement("style"))
    style.id = id
  }
  style.textContent = styleText(parseHidden(store.read()), isPointing)
}

// Not in the tests, which have no document.
if (import.meta.env.DEV && typeof document !== "undefined") {
  syncStyle()
  window.addEventListener("storage", syncStyle)
}
