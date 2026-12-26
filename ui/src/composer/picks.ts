import { shortBatchId as shortTrialId, shorten } from "@/components/sift/format"
import { reasonText } from "@/components/sift/reasonText"
import type { PagePick, TrialListItem } from "@/lib/api"
import type { TrustWarning } from "@/lib/data/trust"

/** A pick in the bar, before it is sent. */
export type Chosen = {
  /** Two picks of the same thing have the same one. */
  id: string
  pick: PagePick
  /** The `data-pick` of each element it is drawn on. */
  marks: readonly string[]
  /** The keys of the trials that the person took out of it. */
  leftOut: readonly string[]
  /** The path and query of the page it is on. */
  address: string
}

type PickedTrial = PagePick["trials"][number]
type TrialName = Pick<PickedTrial, "task" | "config_slug" | "trial_id">

/** The keys of the eval's trials, or null while they are not known. */
export type KnownTrials = ReadonlySet<string> | null

/** The most the server takes with one message, and the longest text of one pick. */
export const MOST_PICKS = 50
const MOST_TRIALS = 300
const MOST_TITLE = 500
const MOST_TEXT = 10_000
const TITLE_QUOTE = 40

export const trialKey = ({ task, config_slug, trial_id }: TrialName) =>
  `${task}/${config_slug}/${trial_id}`

const counted = (count: number, noun: string) =>
  `${count} ${noun}${count === 1 ? "" : "s"}`

function outcome(trials: readonly PickedTrial[]): string {
  const passed = trials.filter(({ verdict }) => verdict === "pass").length
  const failed = trials.filter(({ verdict }) => verdict === "fail").length
  const everyOne = { 1: "", 2: "both " }[trials.length] ?? "all "
  if (passed === trials.length) return `${everyOne}passed`
  if (failed === trials.length) return `${everyOne}failed`
  if (passed + failed === 0) return "no verdict"
  return passed === 0 ? "none passed" : `${passed} passed`
}

function trialsDetail(trials: readonly PickedTrial[], total: number): string {
  const count =
    trials.length === total
      ? counted(total, "trial")
      : `${trials.length} of ${counted(total, "trial")}`
  const hasVerdicts = trials.some(({ verdict }) => verdict)
  return hasVerdicts ? `${count}, ${outcome(trials)}` : count
}

const picked = (trial: TrialListItem): PickedTrial => ({
  task: trial.task,
  config_slug: trial.config_slug,
  trial_id: trial.trial_id,
  verdict: trial.verdict,
  reason: trial.reason,
})

const trialTitle = ({ task, config_slug, trial_id }: TrialName) =>
  `${task} · ${config_slug} · ${shortTrialId(trial_id)}`

/** The trials of one task under one config. */
export function trialsPick(trials: readonly TrialListItem[]): PagePick {
  const [first] = trials
  const kept = trials.slice(0, MOST_TRIALS).map(picked)
  return {
    kind: "trials",
    title:
      trials.length === 1
        ? trialTitle(first)
        : `${first.task} · ${first.config_slug}`,
    detail: trialsDetail(kept, trials.length),
    trials: kept,
  }
}

/**
 * Trials that a page says something of its own about, such as what a check answers on them.
 * They carry no verdict: the ones on such a page are not the trials' own.
 */
export const trialGroupPick = (
  title: string,
  trials: readonly TrialName[],
  detail: string
): PagePick => ({
  kind: "trials",
  title,
  detail,
  trials: trials
    .slice(0, MOST_TRIALS)
    .map(({ task, config_slug, trial_id }) => ({
      task,
      config_slug,
      trial_id,
    })),
})

export const trialPick = (trial: TrialName, detail: string): PagePick =>
  trialGroupPick(trialTitle(trial), [trial], detail)

export function findingPick(
  statement: string,
  trials: readonly TrialListItem[]
): PagePick {
  return {
    ...trialsPick(trials),
    kind: "finding",
    title: shorten(statement, MOST_TITLE),
  }
}

/**
 * A check, a task or a config, with how many trials failed where the page says it, and the
 * reasons of the warning beside its pass rate, because an agent does not see the mark.
 */
export function countPick(
  kind: "check" | "task" | "config",
  name: string,
  { failed, warning }: { failed?: number; warning?: TrustWarning | null } = {}
): PagePick {
  const count =
    failed === undefined
      ? ""
      : kind === "check"
        ? `, fails ${counted(failed, "trial")}`
        : `, ${counted(failed, "failed trial")}`
  const reasons = warning?.reasons
    .map(({ reason, count }) => `${count} ${reasonText(reason)}`)
    .join(", ")
  const warned = reasons ? `, warning beside its pass rate: ${reasons}` : ""
  return { kind, name, title: name, detail: kind + count + warned, trials: [] }
}

export const linePick = ({
  path,
  revision,
  number,
  text,
}: {
  path: string
  revision: number
  /** Its line in the new file, null for a removed one. */
  number: number | null
  text: string
}): PagePick => ({
  kind: "lines",
  title: `${path}, ${linesName(number, number)}`,
  detail: `revision ${revision}`,
  trials: [],
  path,
  revision,
  first_line: number,
  last_line: number,
  text: text.slice(0, MOST_TEXT),
})

function linesName(first: number | null, last: number | null): string {
  if (first === null) return "a removed line"
  return first === last ? `line ${first}` : `lines ${first} to ${last}`
}

/** One pick of lines that follow each other in one file. */
export function joinLines(lines: readonly PagePick[]): PagePick {
  const numbers = lines
    .flatMap(({ first_line, last_line }) => [first_line, last_line])
    .filter((number) => number != null)
  const first = numbers.length > 0 ? Math.min(...numbers) : null
  const last = numbers.length > 0 ? Math.max(...numbers) : null
  const name =
    first === null && lines.length > 1
      ? `${lines.length} removed lines`
      : linesName(first, last)
  return {
    ...lines[0],
    title: `${lines[0].path}, ${name}`,
    first_line: first,
    last_line: last,
    text: lines
      .map(({ text }) => text)
      .join("\n")
      .slice(0, MOST_TEXT),
  }
}

/**
 * A task's prompt as the eval has it. A thing of its own, because most prompts are longer
 * than the bare text a person can point at.
 */
export const promptPick = (task: string, prompt: string): PagePick => ({
  kind: "task",
  name: task,
  title: `Prompt of ${task}`,
  detail: "the task's prompt",
  trials: [],
  text: prompt.slice(0, MOST_TEXT),
})

export const canvasCardPick = (card: {
  id: string
  kind: string
  title: string
  text: string
}): PagePick => ({
  kind: "canvas",
  name: card.id,
  title: `Card: ${shorten(card.title || card.kind, TITLE_QUOTE)}`,
  detail: `a ${card.kind} card on the canvas`,
  trials: [],
  text: `${card.title}\n\n${card.text}`.slice(0, MOST_TEXT),
})

export const canvasStagePick = (stageId: string, title: string): PagePick => ({
  kind: "canvas",
  name: stageId,
  title: `Stage: ${title}`,
  detail: "a stage of the eval on the canvas",
  trials: [],
})

/** The sketch is not copied into the message: the agent reads it with `read_eval`. */
export const wholeCanvasPick = (doc: {
  cards: readonly { kind: string; title: string; text: string }[]
  links: readonly unknown[]
}): PagePick => ({
  kind: "canvas",
  name: "canvas.sift",
  title: `canvas ${counted(doc.cards.length, "card")}`,
  detail: `${counted(doc.cards.length, "card")} and ${counted(doc.links.length, "link")}; the full sketch is in read_eval`,
  trials: [],
})

/** For what sift has no data for: the words themselves, and the screen they are on. */
export const textPick = (text: string, screen: string): PagePick => ({
  kind: "text",
  title: `“${shorten(text, TITLE_QUOTE)}”`,
  detail: `text on ${screen}`,
  trials: [],
  text: text.slice(0, MOST_TEXT),
})

function parts({ pick, leftOut }: Chosen, known: KnownTrials) {
  const isThere = (trial: PickedTrial) => !known || known.has(trialKey(trial))
  const there = pick.trials.filter(isThere)
  return {
    kept: there.filter((trial) => !leftOut.includes(trialKey(trial))),
    deleted: pick.trials.length - there.length,
  }
}

/** It had trials, and none is left to send. */
export const isGone = (chosen: Chosen, known: KnownTrials) =>
  chosen.pick.trials.length > 0 && parts(chosen, known).kept.length === 0

/** The trials that go with the message. */
export const keptTrials = (chosen: Chosen, known: KnownTrials) =>
  parts(chosen, known).kept

export function shownDetail(chosen: Chosen, known: KnownTrials): string {
  const { pick } = chosen
  const { kept, deleted } = parts(chosen, known)
  if (isGone(chosen, known)) return "deleted, not sent"
  if (kept.length === pick.trials.length) return pick.detail
  const detail = trialsDetail(kept, pick.trials.length)
  return deleted > 0 ? `${detail}, ${deleted} deleted` : detail
}

export function picksToSend(
  chosen: readonly Chosen[],
  known: KnownTrials
): PagePick[] {
  return chosen
    .filter((one) => !isGone(one, known))
    .map((one) => ({
      ...one.pick,
      title: whole(one.pick.title),
      text: one.pick.text && whole(one.pick.text),
      detail: shownDetail(one, known),
      trials: keptTrials(one, known),
    }))
}

/** Without half an emoji where the text was cut, which the server refuses as no text at all. */
const whole = (text: string) => text.replace(/\p{Surrogate}/gu, "")

/** Picking a thing a second time takes it out, and so does picking one line of several. */
export function toggled(
  chosen: readonly Chosen[],
  one: Chosen
): readonly Chosen[] {
  if (chosen.some((other) => covers(other, one))) {
    return chosen.filter((other) => !covers(other, one))
  }
  return chosen.length < MOST_PICKS ? [...chosen, one] : chosen
}

type Marked = Pick<Chosen, "id" | "marks">

/** Whether what was chosen is this thing, or several lines with this one among them. */
export const covers = (chosen: Marked, thing: Marked) =>
  chosen.id === thing.id ||
  (thing.marks.length === 1 && chosen.marks.includes(thing.marks[0]))
