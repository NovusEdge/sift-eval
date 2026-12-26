// The answers' types are generated from sift's models: `pnpm gen:api` rewrites
// api.generated.ts after a change to src/sift_eval/api_models.py.
import type { components } from "./api.generated"
import { evalIn } from "./route"
import type { CanvasDoc } from "../screens/eval/canvas/canvasDoc"

type Schemas = components["schemas"]

/** One eval the server offers, as `/api/evals` lists it. */
export type EvalEntry = Schemas["EvalListEntry"]
export type EvalList = Schemas["EvalList"]
export type BatchProgress = Schemas["BatchProgress"]
export type EvalTemplate = "coding-agent" | "python-agent"
export type NewEval = {
  name: string
  template: EvalTemplate
  /** With the coding template only. */
  agent?: "claude" | "codex" | "pi" | "opencode"
  /** One of the list's `new_eval_folders`. */
  folder: string
}
export type EvalDefinition = Schemas["EvalDefinition"]
export type TaskDefinition = Schemas["TaskDefinition"]
export type GraderDefinition = Schemas["GraderDefinition"]
export type Summary = Schemas["Summary"]
export type ConfigReport = Schemas["ConfigReport"]
export type TaskReport = Schemas["TaskReport"]
export type CheckTally = Schemas["CheckTally"]
export type AgentSummary = Schemas["AgentSummary"]
export type StaleTrial = Schemas["StaleTrial"]
/** `checks` names the checks that came back uncertain. */
export type UncertainTrial = Schemas["UncertainTrial"]
export type TrialRef = Pick<
  StaleTrial,
  "config_slug" | "task" | "trial_id" | "run_dir"
>
export type HumanReviewTrial = Schemas["HumanReviewTrial"]
export type HumanReviewOutcome = HumanReviewTrial["outcome"]
export type TrialListItem = Schemas["TrialListItem"]
export type RunStatus = TrialListItem["status"]
/** "ungraded" covers trials with no grade yet and every infra_error trial. */
export type TrialVerdict = TrialListItem["verdict"]
export type TrialDetail = Schemas["TrialDetail"]
export type RunRecord = Schemas["RunRecord"]
export type RunAgent = Schemas["RunAgent"]
export type RunWorkspace = Schemas["RunWorkspace"]
export type TaskSnapshot = Schemas["TaskSnapshot"]
export type GradeRecord = Schemas["GradeRecord"]
export type GradeVerdict = GradeRecord["verdict"]
export type CheckResult = Schemas["CheckResult"]
export type CheckVerdict = CheckResult["verdict"]
export type CheckSpec = Schemas["CheckSettings"]
export type HumanAnnotation = Schemas["HumanAnnotation"]
export type HumanVerdict = HumanAnnotation["verdict"]
export type TraceEvent = TrialDetail["trace"][number]
export type MessageEvent = Schemas["MessageEvent"]
export type ToolCallEvent = Schemas["ToolCallEvent"]
export type ToolResultEvent = Schemas["ToolResultEvent"]
export type UsageEvent = Schemas["UsageEvent"]
export type EvidenceCall = Schemas["EvidenceCall"]
export type EvidenceDiff = Schemas["EvidenceDiff"]
export type EvidenceTrial = Schemas["EvidenceTrial"]
export type BehaviourEvidence = Schemas["BehaviourEvidence"]
export type StaleDecision = Schemas["StaleDecision"]
export type Decision = Schemas["Decision"]
/** A decision in force: a stale one covers nothing. */
export type CoveringDecision = Schemas["CoveringDecision"]
export type ListedDecision = Schemas["ListedDecision"]
export type DecisionList = Schemas["DecisionList"]
/** What a decision would take off the undecided list, a row for each task and behaviour. */
export type DecisionCoverage = Schemas["DecisionCoverage"]

/** A trial whose right answer is known, kept with the eval to test its graders on. */
export type KnownRunEntry = Schemas["KnownRunEntry"]
export type KnownRunDetail = Schemas["KnownRunDetail"]
export type KnownRunList = Schemas["KnownRunList"]

/** What a person asked an agent for, before there is a proposal. */
export type AgentRequest = Schemas["AgentRequest"]
export type AgentRequestList = Schemas["AgentRequestList"]
/** Something a person picked on a page, to go with what they write. */
export type PagePick = Schemas["Pick"]
export type ProposalEntry = Schemas["ProposalEntry"]
export type ProposalList = Schemas["ProposalList"]
export type Proposal = Schemas["ProposalDetail"]
export type ProposalState = Proposal["state"]
export type ProposalRevision = Schemas["ShownRevision"]
export type ProposalExample = Schemas["ShownExample"]
export type ProposalPreview = Schemas["Preview"]
export type ProposalEvidence = Schemas["Evidence"]
export type Resolution = Schemas["Resolution"]
export type VerdictChange = Schemas["VerdictChange"]
export type RegradeScope = Schemas["RegradeScope"]
export type RegradeProgress = Schemas["RegradeProgress"]
/** An agent that works through `sift mcp`, with its last calls, the oldest first. */
export type ConnectedAgent = Schemas["AgentActivity"]
export type AgentCall = Schemas["ToolCall"]
/** What `/api/events` names: the kind of thing to read again. */
export type ChangeKind = Schemas["Change"]["changed"][number]

/** A grade file written by something else than sift can add its own verdict names. */
export type VerdictCounts = Record<TrialVerdict, number> &
  Record<string, number>

// One schema serves the undecided route with verdicts and the one without, and `decided`
// is there only when asked for. The UI asks for both, so for it they are always there.
export type UndecidedRow = Schemas["UndecidedRow"] & { verdicts: VerdictCounts }
/** A behaviour that decisions cover, with all of them. */
export type DecidedRow = UndecidedRow & { decisions: CoveringDecision[] }
export type UndecidedTask = {
  trials: number
  verdicts: VerdictCounts
  undecided: UndecidedRow[]
  decided: DecidedRow[]
}
export type UndecidedReport = Omit<Schemas["UndecidedReport"], "tasks"> & {
  /** Keyed by task name. */
  tasks: Record<string, UndecidedTask>
}

export type SummaryFilters = {
  batch?: string
  experiment?: string
  /** The 12-character agent id. */
  agent?: string
  /** An ISO time; keeps trials that started then or later. */
  since?: string
  /** An ISO time; keeps trials that started before it. */
  until?: string
  /**
   * Whose grades to read, not which trials to keep. Unset, the server picks: its own `--grader`,
   * else the eval's default. It refuses a name the eval does not define.
   */
  grader?: string
}

export type TrialFilters = SummaryFilters & {
  task?: string
  /** Exactly one config slug: `fast` leaves out `fast@model`. */
  config?: string
  verdict?: TrialVerdict
  status?: RunStatus
}

/** The filters the undecided routes read. */
export type UndecidedFilters = Pick<
  TrialFilters,
  "task" | "config" | "batch" | "experiment" | "agent" | "since" | "until"
>

export type NewDecision = {
  behaviour: string
  /** Left out for the one behaviour as written. */
  match?: "pattern"
} & ({ check: string } | { ignored: true })

export class ApiError extends Error {
  readonly status: number
  /** The server's name for the error, such as "eval_not_found"; docs/api.md lists them. */
  readonly code: string | null

  constructor(status: number, message: string, code: string | null = null) {
    super(message)
    this.name = "ApiError"
    this.status = status
    this.code = code
  }
}

export async function fetchEvalList(): Promise<EvalList> {
  if (usesFixtures()) {
    const { fixtureEvals } = await import("./fixtures")
    const evals = fixtureEvals()
    return { evals, new_eval_folders: [], can_add_folders: false }
  }
  return requestJson<EvalList>("/api/evals")
}

export function createEval(wanted: NewEval): Promise<EvalEntry> {
  return postJson<EvalEntry>("/api/evals", wanted)
}

/** Has the server serve this folder from now on. Answers with it as the list names it. */
export function addFolder(path: string): Promise<Schemas["AddedFolder"]> {
  return postJson<Schemas["AddedFolder"]>("/api/folders", { path })
}

/** The route of the eval the address is in. */
function evalRoute(route: string): string {
  const name = encodeURIComponent(evalIn(location.pathname) ?? "")
  return `/api/evals/${name}/${route}`
}

export async function fetchSummary(
  filters: SummaryFilters = {}
): Promise<Summary> {
  if (usesFixtures()) {
    const { fixtureSummary } = await import("./fixtures")
    return fixtureSummary(filters)
  }
  return requestJson<Summary>(evalRoute(`summary${queryString(filters)}`))
}

export async function fetchTrials(
  filters: TrialFilters = {}
): Promise<TrialListItem[]> {
  if (usesFixtures()) {
    const { fixtureTrials } = await import("./fixtures")
    return fixtureTrials(filters)
  }
  const url = evalRoute(`trials${queryString(filters)}`)
  // The route that names an eval wraps its list.
  return (await requestJson<Schemas["TrialList"]>(url)).trials
}

export async function fetchTrial(
  task: string,
  configSlug: string,
  trialId: string
): Promise<TrialDetail> {
  if (usesFixtures()) {
    const { fixtureTrial } = await import("./fixtures")
    const detail = fixtureTrial(task, configSlug, trialId)
    if (detail === null) {
      throw new ApiError(404, "Trial not found", "trial_not_found")
    }
    return detail
  }
  const path = [task, configSlug, trialId].map(encodeURIComponent).join("/")
  return requestJson<TrialDetail>(evalRoute(`trial/${path}`))
}

/** `evalName` is the summary's `suite`. */
export async function fetchDefinition(
  evalName: string
): Promise<EvalDefinition> {
  if (usesFixtures()) {
    const { fixtureDefinition } = await import("./fixtures")
    const definition = fixtureDefinition(evalName)
    if (definition === null) {
      const message = `No eval named '${evalName}'`
      throw new ApiError(404, message, "eval_not_found")
    }
    return definition
  }
  const name = encodeURIComponent(evalName)
  return requestJson<EvalDefinition>(`/api/evals/${name}/definition`)
}

export async function fetchUndecided(
  filters: UndecidedFilters = {}
): Promise<UndecidedReport> {
  if (usesFixtures()) {
    const { fixtureUndecided } = await import("./undecidedFixtures")
    return fixtureUndecided(filters)
  }
  const query = queryString({ ...filters, decided: "1" })
  return requestJson<UndecidedReport>(evalRoute(`undecided/grades${query}`))
}

/** `task` replaces the filter's task. */
export async function fetchEvidence(
  task: string,
  behaviour: string,
  filters: UndecidedFilters = {}
): Promise<BehaviourEvidence> {
  const sent = { ...filters, task }
  if (usesFixtures()) {
    const { fixtureEvidence } = await import("./undecidedFixtures")
    return fixtureEvidence(task, behaviour, sent)
  }
  const query = queryString({ ...sent, behaviour })
  return requestJson<BehaviourEvidence>(evalRoute(`undecided/evidence${query}`))
}

export type RoundList = Schemas["RoundList"]
export type Round = Schemas["Round"]
export type RoundTrial = Schemas["RoundTrial"]
export type RoundKnownRun = Schemas["RoundKnownRun"]
/** Which grader's rounds, and of which batch: the newest when none is named. */
type RoundsOf = { grader?: string; batch?: string }
export type RoundsAsk = RoundsOf & { round?: number; judge?: boolean }

export async function fetchRounds(of: RoundsOf): Promise<RoundList> {
  if (usesFixtures()) {
    return {
      grader: of.grader ?? "",
      batch_id: null,
      rounds: [],
      running: false,
      error: null,
    }
  }
  return requestJson<RoundList>(evalRoute(`rounds${queryString(of)}`))
}

/** Starts grading, and answers with the rounds as they are then. */
export function startRounds(wanted: RoundsAsk): Promise<RoundList> {
  return postJson<RoundList>(evalRoute("rounds"), wanted)
}

export async function fetchDecisions(): Promise<DecisionList> {
  if (usesFixtures()) {
    const { fixtureDecisions } = await import("./undecidedFixtures")
    return fixtureDecisions()
  }
  return requestJson<DecisionList>(evalRoute("decisions"))
}

/** Saves nothing. Counts every saved trial, whatever the screen's filters are. */
export async function fetchDecisionCoverage(
  pattern: string
): Promise<DecisionCoverage> {
  if (usesFixtures()) {
    const { fixtureCoverage } = await import("./undecidedFixtures")
    return fixtureCoverage(pattern)
  }
  // The server refuses a decision with neither a check nor `ignored`; either covers the same.
  return postJson<DecisionCoverage>(evalRoute("decisions/coverage"), {
    behaviour: pattern,
    match: "pattern",
    ignored: true,
  })
}

/** Saves the decision for the behaviour or pattern in every task, and returns it as saved. */
export async function saveDecision(decision: NewDecision): Promise<Decision> {
  if (usesFixtures()) {
    const { saveFixtureDecision } = await import("./undecidedFixtures")
    return saveFixtureDecision(decision)
  }
  return postJson<Decision>(evalRoute("decisions"), decision)
}

export async function removeDecision(decision: Decision): Promise<void> {
  if (usesFixtures()) {
    const { removeFixtureDecision } = await import("./undecidedFixtures")
    return removeFixtureDecision(decision)
  }
  const { behaviour, match, tasks } = decision
  await postJson(evalRoute("decisions/remove"), { behaviour, match, tasks })
}

/** The batches of an eval that recorded their progress, newest first. */
export async function fetchBatchProgress(
  evalName: string
): Promise<BatchProgress[]> {
  if (usesFixtures()) return []
  const url = `/api/evals/${encodeURIComponent(evalName)}/batches/progress`
  return (await requestJson<Schemas["BatchProgressList"]>(url)).batches
}

/** The sample data has none. */
export async function fetchKnownRuns(): Promise<KnownRunList> {
  if (usesFixtures()) return { runs: [], unreadable: [] }
  return requestJson<KnownRunList>(evalRoute("known"))
}

type KnownRunName = Pick<KnownRunEntry, "task" | "name">

const knownRunRoute = ({ task, name }: KnownRunName) =>
  evalRoute(`known/${encodeURIComponent(task)}/${encodeURIComponent(name)}`)

export function fetchKnownRun(run: KnownRunName): Promise<KnownRunDetail> {
  return requestJson<KnownRunDetail>(knownRunRoute(run))
}

/** `digest` is that of the run on the screen: the server refuses one that changed since. */
export function confirmKnownRun(
  run: KnownRunName,
  digest: string
): Promise<KnownRunDetail> {
  return postJson<KnownRunDetail>(`${knownRunRoute(run)}/confirm`, { digest })
}

/** The sample data has no proposals and no agents. */
export async function fetchProposals(): Promise<ProposalList> {
  if (usesFixtures()) return { proposals: [], unreadable: [] }
  return requestJson<ProposalList>(evalRoute("proposals"))
}

export function fetchProposal(id: string): Promise<Proposal> {
  return requestJson<Proposal>(proposalRoute(id))
}

/** "try" allows the checks' commands and models on a few trials, and saves no grade. */
export type ProposalAnswer = "accept" | "send-back" | "reject" | "try"

/** `digest` is that of the revision on the screen: the server refuses one to an older text. */
export function answerProposal(
  id: string,
  answer: ProposalAnswer,
  body: {
    digest: string
    text: string
    picks: PagePick[]
    to?: string
    /** With "accept" only. */
    keep_examples?: boolean
  }
): Promise<Proposal> {
  return postJson<Proposal>(proposalRoute(id, answer), body)
}

export function commentOnProposal(
  id: string,
  body: { text: string; picks: PagePick[]; to?: string }
): Promise<Proposal> {
  return postJson<Proposal>(proposalRoute(id, "comment"), body)
}

/** `comment` is the comment's place in the thread, counted from 1. */
export function resolveComment(id: string, comment: number): Promise<Proposal> {
  return postJson<Proposal>(
    proposalRoute(id, `comments/${comment}/resolve`),
    {}
  )
}

export function reopenComment(id: string, comment: number): Promise<Proposal> {
  return postJson<Proposal>(proposalRoute(id, `comments/${comment}/reopen`), {})
}

function proposalRoute(id: string, answer?: string): string {
  const route = `proposals/${encodeURIComponent(id)}`
  return evalRoute(answer ? `${route}/${answer}` : route)
}

export async function fetchRequests(): Promise<AgentRequestList> {
  if (usesFixtures()) return { requests: [], unreadable: [] }
  return requestJson<AgentRequestList>(evalRoute("requests"))
}

/** `page` is the screen it is written on, as a path inside the eval with its filters. */
export function askAgent(body: {
  text: string
  picks: PagePick[]
  page: string
  /** The id of a connected agent, when only that one is to be given it. */
  to?: string
}): Promise<AgentRequest> {
  return postJson<AgentRequest>(evalRoute("requests"), body)
}

export function withdrawRequest(id: string): Promise<AgentRequest> {
  const route = `requests/${encodeURIComponent(id)}/withdraw`
  return postJson<AgentRequest>(evalRoute(route), {})
}

export type AgentList = Schemas["AgentList"]
/** The agent that sift starts itself when nobody takes a message. */
export type StartedAgent = NonNullable<AgentList["started"]>

export async function fetchAgentList(): Promise<AgentList> {
  if (usesFixtures()) return { agents: [], started: null }
  return requestJson<AgentList>("/api/agents")
}

/** An empty `name` clears the batch's name. */
export async function renameBatch(
  batchId: string,
  name: string
): Promise<void> {
  if (usesFixtures()) throw new Error("Sample data is read only")
  const route = `batches/${encodeURIComponent(batchId)}/name`
  await requestJson(evalRoute(route), {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name }),
  })
}

const canvasRoute = (evalName: string) =>
  `/api/evals/${encodeURIComponent(evalName)}/canvas`

/** The eval's `canvas.sift`, with the tag the next save has to name. */
export async function fetchCanvas(
  evalName: string
): Promise<{ doc: unknown; tag: string }> {
  if (usesFixtures()) {
    return { doc: { version: 1, cards: [], links: [] }, tag: "fixture" }
  }
  const response = await reach(canvasRoute(evalName))
  if (!response.ok) throw await errorFrom(response)
  return {
    doc: await response.json(),
    tag: response.headers.get("ETag") ?? "",
  }
}

/** A conflict means the file changed since `tag` was read. */
export async function saveCanvas(
  evalName: string,
  doc: CanvasDoc,
  tag: string
): Promise<{ tag: string } | { conflict: true }> {
  if (usesFixtures()) throw new Error("Sample data is read only")
  const body = JSON.stringify(doc)
  const response = await reach(canvasRoute(evalName), {
    method: "PUT",
    headers: { "Content-Type": "application/json", "If-Match": tag },
    body,
    // Lets a save outlive a closing page. Browsers refuse it above 64 KiB.
    keepalive: new Blob([body]).size < 64 * 1024,
  })
  if (response.status === 412) return { conflict: true }
  if (!response.ok) throw await errorFrom(response)
  return { tag: response.headers.get("ETag") ?? "" }
}

/** True when `fixtures=1` in the address replaces the server's answers with sample data. */
export function usesFixtures(): boolean {
  return new URLSearchParams(location.search).get("fixtures") === "1"
}

/** Values go untrimmed: a behaviour with a trailing space names another file. */
function queryString(
  filters: TrialFilters & { behaviour?: string; decided?: "1" }
): string {
  const params = new URLSearchParams()
  for (const [name, value] of Object.entries(filters)) {
    // The server's own `config` would add the config's `name@model` slugs.
    if (value) params.set(name === "config" ? "config_slug" : name, value)
  }
  const query = params.toString()
  return query && `?${query}`
}

const NOT_ANSWERING =
  "The sift server is not answering. Start it with: sift serve <eval>"

/** sift sends none of these; a proxy does when it cannot reach sift. */
const PROXY_STATUSES = [502, 503, 504]

function postJson<T>(url: string, body: unknown): Promise<T> {
  return requestJson<T>(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  })
}

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await reach(url, init)
  if (!response.ok) throw await errorFrom(response)
  return response.json()
}

/** `fetch`, saying how to start the server when nothing answers. */
function reach(url: string, init?: RequestInit): Promise<Response> {
  return fetch(url, init).catch((cause: unknown) => {
    throw new Error(NOT_ANSWERING, { cause })
  })
}

export async function errorFrom(response: Response): Promise<ApiError> {
  const { status } = response
  if (PROXY_STATUSES.includes(status)) {
    return new ApiError(status, NOT_ANSWERING)
  }
  const body = await response.json().catch(() => null)
  const message = body?.error ?? `The server answered ${status}`
  return new ApiError(status, message, body?.code)
}
