import { evalIn } from "./route"

export type RunStatus = "ok" | "agent_error" | "infra_error"
export type GradeVerdict = "pass" | "fail" | "uncertain" | "error"
/** "ungraded" covers trials with no grade yet and every infra_error trial. */
export type TrialVerdict = GradeVerdict | "ungraded"
export type CheckVerdict = GradeVerdict | "skipped"
export type HumanVerdict = "pass" | "fail" | "uncertain"

/** One eval the server offers, as `/api/evals` lists it. */
export type EvalEntry = {
  path: string
  /** The folder the eval belongs to. */
  project: string
  /** Null when `eval.toml` could not be read. */
  name: string | null
  /** Why the eval cannot be served, and then every figure is null. */
  error: string | null
  task_count: number | null
  trial_count: number | null
  last_run_at: string | null
  /** One entry for each config with a trial. */
  pass_rates: Record<string, unknown> | null
  /** Null when no trial is graded. */
  lead: {
    config: string
    program: string | null
    model: string | null
    pass_rate: number
    graded: number
    stale_trials: number
    /** Over each of its batches, oldest first. */
    batch_pass_rates: number[]
  } | null
  /** The task with the highest share of failed trials, null when none failed. */
  worst_task: { task: string; failed: number; graded: number } | null
  tasks_failing_every_time: number | null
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

export type TrialRef = {
  config_slug: string
  task: string
  trial_id: string
  run_dir: string
}

export type StaleTrial = TrialRef & {
  stored_hash: string
  expected_hash: string
}

/** `checks` names the checks that came back uncertain. */
export type UncertainTrial = TrialRef & { checks: string[] }

export type CheckTally = {
  ran: number
  /** Every trial the check failed, those graded `error` by another check included. */
  fail: number
  uncertain: number
  error: number
  /** The trials the check failed that were graded `fail`. Absent from an older server. */
  failed_trials?: number
}

export type AgentSummary = {
  program: string | null
  version: string | null
  model: string | null
  trials: number
}

export type TaskReport = {
  n: number
  c: number
  pass_rate: number | null
  "pass@1": number | null
  "pass^1": number | null
  fail: number
  uncertain: number
  error: number
  infra_error: number
}

export type ConfigReport = {
  counts: Record<
    | GradeVerdict
    | "ungraded"
    | "stale"
    | "no_steps"
    | "agent_error"
    | "infra_error",
    number
  >
  suite_pass_rate: number | null
  pooled_pass_rate: number | null
  "pass@1": number | null
  "pass^1": number | null
  cpst_usd: number | null
  duration_p50_ms: number | null
  duration_p95_ms: number | null
  /** Keyed by agent id. */
  agents: Record<string, AgentSummary>
  /** Trials per batch id; trials with no batch are under "untracked". */
  batches: Record<string, number>
  /** Trials per experiment name; trials with none are under "untracked". */
  experiments: Record<string, number>
  layers: Record<string, Record<string, number | null>>
  /** Leaves out a check's results on trials an earlier required check had already failed. */
  checks: Record<
    string,
    CheckTally & { layer: string; tasks: Record<string, CheckTally> }
  >
  tasks: Record<string, TaskReport>
}

export type HumanReviewOutcome = "disagree" | "undecided" | "split"

export type HumanReviewTrial = TrialRef & {
  outcome: HumanReviewOutcome
  sift_verdict: GradeVerdict | null
  stale: boolean
  reviews: { reviewer: string; verdict: HumanVerdict; notes: string }[]
}

export type Summary = {
  suite: string
  grader: string
  k: number
  incomplete_dirs: number
  expected_tasks: string[]
  tasks: string[]
  configs: Record<string, ConfigReport>
  uncertain_trials: UncertainTrial[]
  stale_trials: StaleTrial[]
  human_review: {
    counts: Record<
      HumanReviewOutcome | "reviewed" | "agree" | "not_compared",
      number
    >
    trials: HumanReviewTrial[]
  }
}

export type TrialListItem = {
  task: string
  config: string
  config_slug: string
  trial_id: string
  batch_id: string | null
  experiment: string | null
  agent_id: string
  status: RunStatus
  verdict: TrialVerdict
  duration_ms: number
  cost_usd: number | null
  started_at: string
  human_annotations_count: number
  /**
   * How the saved record is incomplete, empty when it is whole: "no steps recorded",
   * "run stopped at its timeout", "diff truncated", "diff capture failed".
   */
  record_gaps: string[]
}

export type TaskDefinition = {
  name: string
  prompt: string
  tags: string[]
  has_hidden_tests: boolean
}

export type GraderDefinition = {
  name: string
  /** In the order the grader runs them. */
  checks: Pick<CheckSpec, "name" | "type" | "layer" | "required">[]
}

/** What the eval's files define, whether or not a trial has run. */
export type EvalDefinition = {
  name: string
  description: string
  /** Can name a config or a grader that the eval does not define. */
  default_config: string
  default_grader: string
  configs: string[]
  tasks: TaskDefinition[]
  graders: GraderDefinition[]
}

export type MessageEvent = {
  type: "message"
  role: string
  content: unknown
  turn: number
  /** ISO 8601 in UTC. This and the other such fields are absent where the program printed none. */
  at?: string
}

export type ToolCallEvent = {
  type: "tool_call"
  id: string
  /** The agent or a runner writes the trace, and sift serves a call that lacks either field. */
  name?: string
  args?: Record<string, unknown>
  turn: number
  at?: string
}

export type ToolResultEvent = {
  type: "tool_result"
  id: string
  /** Empty for Claude Code, whose results carry only the call id. */
  name: string
  output: unknown
  /** A trace the runner wrote itself can leave it out. */
  is_error?: boolean
  turn: number
  at?: string
  /** How long the call ran. */
  ms?: number
  /** What a shell command returned. */
  exit_code?: number
}

export type UsageEvent = {
  type: "usage"
  input_tokens: number
  output_tokens: number
  model?: string
  cost_usd?: number
}

export type TraceEvent =
  MessageEvent | ToolCallEvent | ToolResultEvent | UsageEvent

export type TaskSnapshot = {
  name: string
  prompt: string
  workspace: string | null
  immutable_paths: string[]
  /** The directory of hidden tests copied in for grading, or null when there are none. */
  overlay: string | null
  tags: string[]
  expected: Record<string, unknown>
  extra?: Record<string, unknown>
}

export type RunAgent = {
  program?: string | null
  version?: string | null
  model?: string | null
  [key: string]: unknown
}

export type RunWorkspace = {
  source?: string
  /** Where the agent worked, a folder sift deletes after the trial. Older runs lack it. */
  path?: string
  baseline_tree_sha?: string
  changed_files?: { added?: string[]; modified?: string[]; deleted?: string[] }
  has_diff?: boolean
  diff_truncated?: boolean
  diff_capture_failed?: boolean
}

export type RunRecord = {
  schema_version: number
  sift_version: string | null
  agent: RunAgent | null
  agent_id: string
  batch_id: string | null
  experiment: string | null
  suite: string
  task: string
  config: string
  config_slug: string
  model: string | null
  trial_id: string
  started_at: string
  finished_at: string
  duration_ms: number
  status: RunStatus
  exit_code: number | null
  timed_out: boolean
  error: string | null
  usage: {
    input_tokens?: number
    output_tokens?: number
    cost_usd?: number
  } | null
  workspace: RunWorkspace | null
  /** Empty on a record that was saved without one. */
  task_snapshot: Partial<TaskSnapshot>
  config_snapshot: Record<string, unknown>
  warnings: string[]
}

export type CheckSpec = {
  name: string
  type: string
  layer: string
  required: boolean
  needs_workspace: boolean
  use_sandbox: boolean
  timeout_secs: number
  config: Record<string, unknown>
}

export type CheckResult = {
  name: string
  type: string
  layer: string
  verdict: CheckVerdict
  /** False when an earlier required check had already failed the trial. */
  counted: boolean
  score: number | null
  metrics: Record<string, unknown>
  notes: string
  details: Record<string, unknown>
}

export type GradeRecord = {
  schema_version: number
  grader: string
  grader_hash: string
  /** Empty on a grade that was saved without them. */
  hash_inputs: {
    grader?: { name: string; checks: CheckSpec[] }
    sift_version?: string
    exec_scripts?: Record<string, string>
    overlay_files?: Record<string, string>
  }
  verdict: GradeVerdict
  graded_at: string
  run_status: RunStatus
  checks: CheckResult[]
  checker_errors: string[]
}

export type HumanAnnotation = {
  reviewer: string
  verdict: HumanVerdict
  notes: string
  annotated_at: string
}

export type TrialDetail = {
  run: RunRecord
  grade: GradeRecord | null
  /** The grader has changed since this trial was graded. */
  stale: boolean
  /** Empty when no diff was captured. */
  diff: string
  output: string
  stderr: string
  trace: TraceEvent[]
  /** Keyed by reviewer. */
  human_annotations: Record<string, HumanAnnotation>
}

/** The filters the undecided routes read. */
export type UndecidedFilters = Pick<
  TrialFilters,
  "task" | "config" | "batch" | "experiment" | "agent" | "since" | "until"
>

/** A grade file written by something else than sift can add its own verdict names. */
export type VerdictCounts = Record<TrialVerdict, number> &
  Record<string, number>

export type UndecidedRow = {
  behaviour: string
  trials: number
  verdicts: VerdictCounts
}

/** A behaviour that decisions cover, with all of them. */
export type DecidedRow = UndecidedRow & { decisions: CoveringDecision[] }

export type UndecidedTask = {
  trials: number
  verdicts: VerdictCounts
  undecided: UndecidedRow[]
  decided: DecidedRow[]
}

export type StaleDecision = {
  behaviour: string
  check: string | null
  /** What the eval no longer has, such as "check no_network". */
  gone: string
  /** The tasks the decision is limited to, empty for all. Absent from an older server. */
  tasks?: string[]
}

export type UndecidedReport = {
  suite: string
  grader: string
  decisions_file: string
  /** Keyed by task name. */
  tasks: Record<string, UndecidedTask>
  incomplete_dirs: number
  /** Null under any filter, where a decision can look unused while other trials use it. */
  unused_decisions: string[] | null
  stale_decisions: StaleDecision[]
  custom_ignore_globs: string[]
}

export type EvidenceCall = {
  name: string
  turn: number | null
  /** The arguments as JSON text, which does not parse when `truncated`. */
  args_json: string
  truncated: boolean
}

export type EvidenceDiff = {
  lines: string[]
  truncated: boolean
  added: number
  removed: number
  binary: boolean
  renamed_from: string | null
}

export type EvidenceTrial = {
  config_slug: string
  trial_id: string
  started_at: string
  verdict: TrialVerdict
  record_gaps: string[]
  /** Set for a tool, with `calls`. */
  call_count?: number
  calls?: EvidenceCall[]
  /** Set for a file; null when the saved patch lacks it. */
  diff?: EvidenceDiff | null
}

export type BehaviourEvidence = {
  task: string
  behaviour: string
  grader: string
  /** Every trial that shows the behaviour; `trials` holds the newest of them. */
  trial_count: number
  trials: EvidenceTrial[]
}

export type Decision = {
  behaviour: string
  match: "exact" | "pattern"
  check?: string
  ignored?: true
  tasks?: string[]
  decided_at?: string
}

/** A decision in force: a stale one covers nothing. */
export type CoveringDecision = Decision & {
  /** Only a decision from the file sift saves can be removed by a request. */
  source: "file" | "saved"
}

export type ListedDecision = CoveringDecision & { stale: boolean }

export type DecisionList = {
  grader: string
  decisions_file: string
  saved_decisions_file: string
  decisions: ListedDecision[]
}

export type NewDecision = {
  behaviour: string
  /** Left out for the one behaviour as written. */
  match?: "pattern"
} & ({ check: string } | { ignored: true })

/** What a decision would take off the undecided list, a row for each task and behaviour. */
export type DecisionCoverage = {
  covered: { task: string; behaviour: string; trials: number }[]
}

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

export async function fetchEvals(): Promise<EvalEntry[]> {
  if (usesFixtures()) {
    const { fixtureEvals } = await import("./fixtures")
    return fixtureEvals()
  }
  return (await requestJson<{ evals: EvalEntry[] }>("/api/evals")).evals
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
  return (await requestJson<{ trials: TrialListItem[] }>(url)).trials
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
  const response = await fetch(url, init).catch((cause: unknown) => {
    throw new Error(NOT_ANSWERING, { cause })
  })
  if (!response.ok) throw await errorFrom(response)
  return response.json()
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
