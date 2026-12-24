import {
  ApiError,
  type BehaviourEvidence,
  type CoveringDecision,
  type Decision,
  type DecisionCoverage,
  type DecisionList,
  type EvidenceDiff,
  type EvidenceTrial,
  type ListedDecision,
  type NewDecision,
  type TrialDetail,
  type UndecidedFilters,
  type UndecidedReport,
  type UndecidedRow,
  type UndecidedTask,
  type VerdictCounts,
} from "./api"
import { matchesPattern } from "./data/behaviourPattern"
import { isSamePlace, withDecision, withoutDecision } from "./data/undecided"
import {
  fixtureDefinition,
  fixtureDetails,
  fixtureRecordGaps,
  GRADER,
  SUITE,
} from "./fixtures"

const INCOMPLETE_PREFIX = "incomplete record: "
const DECISIONS_DIR = `/home/dev/evals/${SUITE}/decisions`
const DECIDED_AT = "2026-12-22T08:30:00Z"

const EVIDENCE_TRIALS = 5
const EVIDENCE_CALLS_PER_TRIAL = 3
const EVIDENCE_ARGS_CHARS = 2000
const EVIDENCE_DIFF_LINES = 20

/** A reload resets it. */
let store: DecisionList = {
  grader: GRADER,
  decisions_file: `${DECISIONS_DIR}/${GRADER}.toml`,
  saved_decisions_file: `${DECISIONS_DIR}/${GRADER}.json`,
  decisions: [
    listed("file", {
      behaviour: "file:app/models/**",
      match: "pattern",
      check: "tests_pass",
    }),
    listed("file", {
      behaviour: "file:docs/**",
      match: "pattern",
      ignored: true,
    }),
    listed("saved", {
      behaviour: "tool:Glob",
      match: "exact",
      check: "no_network",
      decided_at: DECIDED_AT,
    }),
    listed("saved", {
      behaviour: "tool:Read",
      match: "exact",
      ignored: true,
      decided_at: DECIDED_AT,
    }),
  ],
}

export function fixtureUndecided(filters: UndecidedFilters): UndecidedReport {
  const decisions = fixtureDecisions().decisions
  const inForce = decisions.filter((decision) => !decision.stale)
  const used = new Set<ListedDecision>()
  const tasks: Record<string, UndecidedTask> = {}
  const details = [...fixtureDetails(filters)].sort((a, b) =>
    a.run.task < b.run.task ? -1 : 1
  )
  for (const detail of details) {
    const verdict = detail.grade?.verdict ?? "ungraded"
    const task = (tasks[detail.run.task] ??= {
      trials: 0,
      verdicts: noVerdicts(),
      undecided: [],
      decided: [],
    })
    task.trials += 1
    task.verdicts[verdict] += 1
    for (const behaviour of behavioursOf(detail)) {
      // No decision covers an incomplete record.
      const covering = behaviour.startsWith(INCOMPLETE_PREFIX)
        ? []
        : inForce.filter((each) => covers(each, behaviour))
      covering.forEach((decision) => used.add(decision))
      const rows: UndecidedRow[] =
        covering.length > 0 ? task.decided : task.undecided
      let row = rows.find((each) => each.behaviour === behaviour)
      if (!row) {
        row = { behaviour, trials: 0, verdicts: noVerdicts() }
        rows.push(row)
        if (covering.length > 0) {
          Object.assign(row, { decisions: covering.map(withoutStale) })
        }
      }
      row.trials += 1
      row.verdicts[verdict] += 1
    }
  }
  for (const { undecided, decided } of Object.values(tasks)) {
    undecided.sort(byMostShown)
    decided.sort(byMostShown)
  }

  const isFiltered = Object.values(filters).some(Boolean)
  return {
    suite: SUITE,
    grader: GRADER,
    decisions_file: store.decisions_file,
    tasks,
    incomplete_dirs: 0,
    unused_decisions: isFiltered
      ? null
      : inForce.filter((d) => !used.has(d)).map((d) => d.behaviour),
    stale_decisions: decisions
      .filter((decision) => decision.stale)
      .map(({ behaviour, check, tasks }) => ({
        behaviour,
        check: check ?? null,
        gone: `check ${check}`,
        tasks: tasks ?? [],
      })),
    custom_ignore_globs: ["coverage/**"],
  }
}

export function fixtureEvidence(
  task: string,
  behaviour: string,
  filters: UndecidedFilters
): BehaviourEvidence {
  const showing = fixtureDetails({ ...filters, task })
    .filter((detail) => behavioursOf(detail).has(behaviour))
    .sort((a, b) => (a.run.trial_id < b.run.trial_id ? 1 : -1))
  return {
    task,
    behaviour,
    grader: GRADER,
    trial_count: showing.length,
    trials: showing
      .slice(0, EVIDENCE_TRIALS)
      .map((detail) => evidenceTrial(detail, behaviour)),
  }
}

export function fixtureDecisions(): DecisionList {
  return store
}

export function saveFixtureDecision(decision: NewDecision): Decision {
  refuseIfReadOnly()
  refuseIfTooManyStars(decision.behaviour, decision.match)
  refuseIfMadeToFail(decision.behaviour)
  const saved: Decision = {
    ...decision,
    match: decision.match ?? "exact",
    decided_at: new Date().toISOString().replace(/\.\d+Z$/, "Z"),
  }
  store = withDecision(store, saved)
  return saved
}

export function fixtureCoverage(pattern: string): DecisionCoverage {
  refuseIfReadOnly()
  refuseIfTooManyStars(pattern, "pattern")
  const { tasks } = fixtureUndecided({})
  return {
    covered: Object.entries(tasks).flatMap(([task, { undecided }]) =>
      undecided
        .filter(
          ({ behaviour }) =>
            !behaviour.startsWith(INCOMPLETE_PREFIX) &&
            matchesPattern(pattern, behaviour)
        )
        .map(({ behaviour, trials }) => ({ task, behaviour, trials }))
    ),
  }
}

export function removeFixtureDecision(removed: Decision): void {
  refuseIfReadOnly()
  const isSaved = store.decisions.some(
    (decision) => decision.source === "saved" && isSamePlace(decision, removed)
  )
  if (!isSaved) {
    throw new ApiError(
      404,
      `No saved decision for '${removed.behaviour}' with that match and those tasks. ` +
        "A decision in the hand-edited file is removed there",
      "decision_not_found"
    )
  }
  store = withoutDecision(store, removed)
}

/** `readonly=1` in the address stands in for a server that accepts no writes. */
function refuseIfReadOnly() {
  if (new URLSearchParams(location.search).get("readonly") !== "1") return
  throw new ApiError(
    403,
    "Refused: this server is bound to a non-loopback address and accepts no " +
      "writes. Start it with --allow-remote-writes to accept them",
    "remote_writes_off"
  )
}

function refuseIfTooManyStars(behaviour: string, match?: Decision["match"]) {
  if (match !== "pattern" || behaviour.split("*").length - 1 <= 8) return
  throw new ApiError(
    400,
    `decision (${behaviour}) has more than 8 '*' characters`,
    "invalid_request"
  )
}

/** `fail=<behaviour>` in the address makes saving that one fail, as a full disk would. */
function refuseIfMadeToFail(behaviour: string) {
  if (new URLSearchParams(location.search).get("fail") !== behaviour) return
  throw new ApiError(500, "The decisions file cannot be written", "internal")
}

/** A decision is stale when the grader no longer has its check. */
function listed(
  source: ListedDecision["source"],
  decision: Decision
): ListedDecision {
  const checks = fixtureDefinition(SUITE)?.graders[0].checks ?? []
  const stale =
    decision.check !== undefined &&
    !checks.some((check) => check.name === decision.check)
  return { ...decision, source, stale }
}

/** A decision as the undecided routes give it on a line. */
function withoutStale(listedDecision: ListedDecision): CoveringDecision {
  const decision: CoveringDecision & { stale?: boolean } = { ...listedDecision }
  delete decision.stale
  return decision
}

function byMostShown(a: UndecidedRow, b: UndecidedRow): number {
  return b.trials - a.trials || (a.behaviour < b.behaviour ? -1 : 1)
}

function covers({ match, behaviour }: Decision, shown: string): boolean {
  if (match === "exact") return shown === behaviour
  return matchesPattern(behaviour, shown)
}

function behavioursOf(detail: TrialDetail): Set<string> {
  const behaviours = new Set(
    fixtureRecordGaps(detail).map((gap) => INCOMPLETE_PREFIX + gap)
  )
  for (const event of detail.trace) {
    if (event.type === "tool_call") behaviours.add(`tool:${event.name}`)
  }
  const changed = detail.run.workspace?.changed_files
  for (const paths of Object.values(changed ?? {})) {
    for (const path of paths) behaviours.add(`file:${path}`)
  }
  return behaviours
}

function evidenceTrial(detail: TrialDetail, behaviour: string): EvidenceTrial {
  const { run, grade } = detail
  const trial: EvidenceTrial = {
    config_slug: run.config_slug,
    trial_id: run.trial_id,
    started_at: run.started_at,
    verdict: grade?.verdict ?? "ungraded",
    record_gaps: fixtureRecordGaps(detail),
  }
  if (behaviour.startsWith("tool:")) {
    const name = behaviour.slice("tool:".length)
    const calls = detail.trace.flatMap((event) =>
      event.type === "tool_call" && event.name === name ? [event] : []
    )
    trial.call_count = calls.length
    trial.calls = calls
      .slice(0, EVIDENCE_CALLS_PER_TRIAL)
      .map(({ turn, args }) => {
        const argsJson = JSON.stringify(args ?? null)
        return {
          name,
          turn,
          args_json: argsJson.slice(0, EVIDENCE_ARGS_CHARS),
          truncated: argsJson.length > EVIDENCE_ARGS_CHARS,
        }
      })
  } else if (behaviour.startsWith("file:")) {
    trial.diff = fileDiff(detail.diff, behaviour.slice("file:".length))
  }
  return trial
}

function fileDiff(patch: string, path: string): EvidenceDiff | null {
  const section = patch
    .split(/^diff --git /m)
    .find((each) => each.startsWith(`a/${path} b/`))
  if (!section) return null
  const hunk = section.slice(section.indexOf("\n@@") + 1).trimEnd()
  const lines = hunk.split("\n")
  return {
    lines: lines.slice(0, EVIDENCE_DIFF_LINES),
    truncated: lines.length > EVIDENCE_DIFF_LINES,
    added: lines.filter((line) => line.startsWith("+")).length,
    removed: lines.filter((line) => line.startsWith("-")).length,
    binary: false,
    renamed_from: null,
  }
}

function noVerdicts(): VerdictCounts {
  return { pass: 0, fail: 0, uncertain: 0, error: 0, ungraded: 0 }
}
