import { formatAgo, formatDay } from "@/components/sift/format"
import type { AgentCall, ConnectedAgent } from "@/lib/api"
import { proposalPath, trialPath } from "@/lib/route"

export type Tense = "present" | "past"

/** What says which call it was. */
type NamedCall = Pick<AgentCall, "tool" | "about">

/** `about` holds only what the call named, so any key can be missing. */
function words({ tool, about }: NamedCall): [string, string, string?] {
  const { task, config_slug: config, proposal_id: proposalId } = about
  const trial = [task, config].filter(Boolean).join(" · ")
  switch (tool) {
    case "list_evals":
      return ["listing evals", "Listed evals"]
    case "read_eval":
      return ["reading the eval", "Read the eval"]
    case "read_report":
      return config
        ? ["reading the report of", "Read the report of", config]
        : ["reading the report", "Read the report"]
    case "list_trials":
      return trial
        ? ["listing trials of", "Listed trials of", trial]
        : ["listing trials", "Listed trials"]
    case "read_trial":
      return trial
        ? ["reading trial", "Read trial", trial]
        : ["reading a trial", "Read a trial"]
    case "list_unchecked": {
      const what = "what no check covers"
      return task
        ? [`looking at ${what} in`, `Looked at ${what} in`, task]
        : [`looking at ${what}`, `Looked at ${what}`]
    }
    case "list_check_types":
      return ["listing check types", "Listed check types"]
    case "propose_change":
      return proposalId
        ? ["sending a revision of", "Sent a revision of", "a proposal"]
        : ["sending", "Sent", "a proposal"]
    case "read_requests":
      return ["reading your requests", "Read your requests"]
    case "close_request":
      return ["closing a request", "Closed a request"]
    case "read_proposal":
      return ["reading", "Read", "a proposal"]
    case "reply_to_proposal":
      return ["replying to", "Replied to", "a proposal"]
    case "try_on_examples":
      return ["trying the checks of", "Tried the checks of", "a proposal"]
    case "regrade":
      return ["regrading for", "Regraded for", "a proposal"]
    default:
      return [tool, tool]
  }
}

/** The action as a verb and what it acts on, which a page can link. */
export function callWords(
  call: NamedCall,
  tense: Tense
): { lead: string; subject: string } {
  const [present, past, subject = ""] = words(call)
  return { lead: tense === "present" ? present : past, subject }
}

export function callSentence(call: NamedCall, tense: Tense): string {
  const { lead, subject } = callWords(call, tense)
  return subject ? `${lead} ${subject}` : lead
}

/** The page of the trial or proposal that the call names, inside its eval. */
export function callTarget({ tool, about }: AgentCall): string | null {
  const { task, config_slug: config, trial_id: trialId } = about
  if (tool === "read_trial" && task && config && trialId) {
    return trialPath(task, config, trialId)
  }
  return about.proposal_id ? proposalPath(about.proposal_id) : null
}

export type FoldedCall = { call: AgentCall; times: number }

/**
 * Newest first, with repeats in a row as one line at the time of the last one. sift keeps one
 * entry for identical calls in a row and counts them in `times`, so a line's count is their
 * sum; entries that differ only in what a line does not show are folded here.
 */
export function foldCalls(calls: readonly AgentCall[]): FoldedCall[] {
  const lines: FoldedCall[] = []
  let previousKey = ""
  for (const call of calls.toReversed()) {
    const key = JSON.stringify([
      callSentence(call, "past"),
      callTarget(call),
      call.about.eval_name,
    ])
    const times = call.times ?? 1
    if (key === previousKey) lines[lines.length - 1].times += times
    else lines.push({ call, times })
    previousKey = key
  }
  return lines
}

/** As `STUCK_AFTER` in agent_requests.py has it. */
const STUCK_AFTER = 5

/** The call that an agent keeps making and that keeps returning the same, if it is its latest. */
export function repeatedCall({
  calls = [],
}: Pick<ConnectedAgent, "calls">): { call: AgentCall; times: number } | null {
  const call = calls.at(-1)
  const times = (call?.unchanged ?? 0) + 1
  return call && times >= STUCK_AFTER ? { call, times } : null
}

export const lowerFirst = (words: string) =>
  words.charAt(0).toLowerCase() + words.slice(1)

/** "Stuck: read trial checkout · gpt 230 times", of a call that changed nothing each time. */
export const stuckWords = (call: NamedCall, times: number) =>
  `Stuck: ${lowerFirst(callSentence(call, "past"))} ${times} times`

/** An agent that has not called sift for this long is not at work on what it holds. */
const QUIET_MS = 10 * 60_000

/** "No call for 12 min", once the agent's latest call is that old. Null before. */
export function quietWords(lastCallAt: string, now: number): string | null {
  if (now - Date.parse(lastCallAt) < QUIET_MS) return null
  const ago = formatAgo(lastCallAt, now)
  // A day old and it is a date.
  return ago.endsWith(" ago")
    ? `No call for ${ago.slice(0, -" ago".length)}`
    : `No call since ${ago}`
}

/** Served paths are the server's, so either separator can be in them. */
export function servesEval(
  servedPaths: readonly string[],
  evalFolder: string
): boolean {
  return servedPaths.some((path) => {
    const folder = path.replace(/[\\/]+$/, "")
    return (
      evalFolder === folder ||
      evalFolder.startsWith(`${folder}/`) ||
      evalFolder.startsWith(`${folder}\\`)
    )
  })
}

/** An agent is doing its last action for this long. */
const WORKING_MS = 60_000

export function isDoing(
  { calls = [] }: Pick<ConnectedAgent, "calls">,
  now: number
): boolean {
  const last = calls.at(-1)
  return last !== undefined && now - Date.parse(last.at) < WORKING_MS
}

export function connectedFor(startedAt: string, now: number): string {
  const minutes = Math.floor((now - Date.parse(startedAt)) / 60_000)
  if (minutes < 1) return "connected just now"
  if (minutes >= 24 * 60) return `connected ${formatDay(startedAt)}`
  const [count, unit] =
    minutes < 60 ? [minutes, "minute"] : [Math.floor(minutes / 60), "hour"]
  return `connected ${count} ${unit}${count === 1 ? "" : "s"} ago`
}
