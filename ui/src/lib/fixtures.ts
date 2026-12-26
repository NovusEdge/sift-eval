import type {
  CheckResult,
  CheckSpec,
  CheckTally,
  CheckVerdict,
  ConfigReport,
  EvalDefinition,
  EvalEntry,
  GradeVerdict,
  StaleTrial,
  Summary,
  SummaryFilters,
  TaskReport,
  TaskSnapshot,
  TraceEvent,
  TrialDetail,
  TrialFilters,
  TrialListItem,
  UncertainTrial,
} from "./api"
import { shortReason } from "../screens/failures/trialRecord"

export const SUITE = "my-coding-eval"
export const GRADER = "default"
const SIFT_VERSION = "0.1.3"
const RUNS_DIR = `/home/dev/evals/${SUITE}/runs/${SUITE}`

type TaskFixture = {
  name: string
  tags: string[]
  prompt: string
  file: string
  hunk: string
  hasHiddenTests: boolean
  /** Added to a trial's score: a low value makes the task fail more often. */
  ease: number
}

const TASKS: TaskFixture[] = [
  {
    name: "migrate-orm-models",
    tags: ["refactor", "database"],
    prompt:
      "Move the models in app/models from the legacy Query API to select(). Keep every public function's signature, and do not change the tests.",
    file: "app/models/order.py",
    hunk: `@@ -18,3 +18,4 @@ class Order(Base):
     @classmethod
     def open_for(cls, session, user_id):
-        return session.query(cls).filter_by(user_id=user_id, closed_at=None).all()
+        stmt = select(cls).where(cls.user_id == user_id, cls.closed_at.is_(None))
+        return list(session.scalars(stmt))`,
    hasHiddenTests: false,
    ease: -0.85,
  },
  {
    name: "split-billing-module",
    tags: ["refactor"],
    prompt:
      "app/billing/__init__.py holds invoices, refunds and tax rules. Split it into one module for each, and keep `from app.billing import ...` working.",
    file: "app/billing/__init__.py",
    hunk: `@@ -1,2 +1,3 @@
-from datetime import date
-from decimal import Decimal
+from app.billing.invoices import Invoice, issue_invoice
+from app.billing.refunds import refund
+from app.billing.tax import tax_for`,
    hasHiddenTests: false,
    ease: -0.55,
  },
  {
    name: "fix-flaky-retry",
    tags: ["bug", "concurrency"],
    prompt:
      "tests/test_retry.py::test_backoff fails about one run in ten. Find the cause and fix it in the code, not in the test.",
    file: "app/retry.py",
    hunk: `@@ -31,5 +31,5 @@ def retry(call, attempts=3, base_delay=0.1):
     for attempt in range(attempts):
         try:
             return call()
         except TransientError:
-            time.sleep(random.random() * base_delay)
+            clock.sleep(base_delay * 2**attempt)`,
    hasHiddenTests: true,
    ease: -0.3,
  },
  {
    name: "cache-user-lookup",
    tags: ["performance"],
    prompt:
      "get_user() runs one query per call and is called in a loop. Cache it for the length of a request, and drop the entry when the user is saved.",
    file: "app/users.py",
    hunk: `@@ -9,1 +9,4 @@ def get_user(user_id):
-    return session.get(User, user_id)
+    cache = request_cache()
+    if user_id not in cache:
+        cache[user_id] = session.get(User, user_id)
+    return cache[user_id]`,
    hasHiddenTests: true,
    ease: 0,
  },
  {
    name: "add-pagination",
    tags: ["feature", "api"],
    prompt:
      "Add `limit` and `cursor` parameters to GET /orders. The default limit is 50 and the maximum is 200.",
    file: "app/api/orders.py",
    hunk: `@@ -12,3 +12,4 @@ router = APIRouter()
 @router.get("/orders")
-def list_orders():
-    return Order.all()
+def list_orders(limit: int = 50, cursor: str | None = None):
+    page = Order.page(limit=min(limit, 200), after=cursor)
+    return {"items": page.items, "next": page.next_cursor}`,
    hasHiddenTests: false,
    ease: 0.2,
  },
  {
    name: "add-cli-flag",
    tags: ["feature", "cli"],
    prompt:
      "Add a --dry-run flag to `manage.py import` that prints what would be written and writes nothing.",
    file: "manage.py",
    hunk: `@@ -44,2 +44,5 @@ def import_command(args):
     rows = read_rows(args.path)
+    if args.dry_run:
+        print_rows(rows)
+        return
     write_rows(rows)`,
    hasHiddenTests: false,
    ease: 0.45,
  },
  {
    name: "rename-config-key",
    tags: ["refactor"],
    prompt:
      "Rename the setting `db_url` to `database_url` everywhere. Keep reading the old name, with a deprecation warning.",
    file: "app/settings.py",
    hunk: `@@ -7,1 +7,3 @@ class Settings:
-    db_url = env("DB_URL")
+    database_url = env("DATABASE_URL", default=None)
+    if database_url is None and (database_url := env("DB_URL", default=None)):
+        warnings.warn("DB_URL is now DATABASE_URL", DeprecationWarning)`,
    hasHiddenTests: false,
    ease: 0.6,
  },
  {
    name: "update-readme-links",
    tags: ["docs"],
    prompt:
      "The documentation moved from /wiki to /docs. Update the links in README.md.",
    file: "README.md",
    hunk: `@@ -21,1 +21,1 @@ ## Documentation
-- [Setup](https://example.com/wiki/setup)
+- [Setup](https://example.com/docs/setup)`,
    hasHiddenTests: false,
    ease: 0.9,
  },
]

type ConfigFixture = {
  name: string
  program: "claude" | "codex"
  model: string
  /** The program's version in each batch. */
  versions: [string, string, string]
  meanCostUsd: number
  meanDurationMs: number
  /** Added to a trial's score in each batch. */
  skill: [number, number, number]
}

const CONFIGS: ConfigFixture[] = [
  {
    name: "careful",
    program: "claude",
    model: "claude-opus-5-6",
    versions: ["2.1.84", "2.1.90", "2.1.90"],
    meanCostUsd: 0.42,
    meanDurationMs: 260_000,
    skill: [0.25, 0.3, 0.35],
  },
  {
    name: "default",
    program: "claude",
    model: "claude-sonnet-5-6",
    versions: ["2.1.84", "2.1.90", "2.1.90"],
    meanCostUsd: 0.18,
    meanDurationMs: 150_000,
    skill: [-0.05, 0, 0.3],
  },
  {
    name: "fast",
    program: "codex",
    model: "gpt-5-codex",
    versions: ["codex-cli 0.98.0", "codex-cli 0.98.0", "codex-cli 0.98.0"],
    meanCostUsd: 0.06,
    meanDurationMs: 70_000,
    skill: [-0.1, -0.25, -0.3],
  },
]

const BATCHES = [
  { start: "2026-12-04T09:15:00Z", experiment: null, repeats: 1 },
  { start: "2026-12-13T14:02:00Z", experiment: "prompt-v2", repeats: 2 },
  { start: "2026-12-21T10:40:00Z", experiment: "prompt-v2", repeats: 2 },
]

const CHECKS: CheckSpec[] = [
  checkSpec("no_forbidden_files", "diff_guard", "behavior", true, {
    immutable_paths: ["tests/**"],
  }),
  checkSpec("tests_pass", "test_truth", "outcome", true, {
    cmd: "pytest -q",
    framework: "pytest",
  }),
  checkSpec("lint_clean", "command", "outcome", true, { cmd: "ruff check ." }),
  checkSpec("diff_is_minimal", "decision_model", "outcome", false, {
    questions: [
      { key: "minimal", text: "Does the diff change only what the task asks?" },
    ],
  }),
]

const PASSED = 74
const FAILED_BY_CHECK = {
  no_forbidden_files: 7,
  tests_pass: 22,
  lint_clean: 4,
  diff_is_minimal: 2,
}
const FAILED = Object.values(FAILED_BY_CHECK).reduce((a, b) => a + b, 0)

/** Their hidden tests changed after the first batch, which made its grades stale. */
const TASKS_CHANGED_AFTER_FIRST_BATCH = ["fix-flaky-retry", "cache-user-lookup"]

const TIMEOUT_SECS = 900

const TEST_FAILURE = "FAILED tests/test_app.py::test_main\n2 failed, 41 passed"
const TEST_SUCCESS = "43 passed in 3.12s"

/** A trial before its record is written out: what ran, and how it ended. */
type TrialPlan = {
  task: TaskFixture
  config: ConfigFixture
  batch: number
  startedAt: Date
  score: number
  verdict: "pass" | "fail" | "uncertain"
  failedCheck: string | null
  timedOut: boolean
  hasCost: boolean
  hasTrace: boolean
}

const DETAILS: TrialDetail[] = planTrials().map(writeDetail)

/** The one eval the sample data stands for, so the home and the switcher never list it. */
export function fixtureEvals(): EvalEntry[] {
  return [
    {
      path: "",
      project: "",
      name: fixtureSummary().suite,
      error: null,
      task_count: null,
      trial_count: null,
      last_run_at: null,
      grader: null,
      pass_rates: null,
      lead: null,
      worst_task: null,
      tasks_failing_every_time: null,
      open_proposals: null,
      guide_path: null,
      run_script_path: null,
    },
  ]
}

export function fixtureSummary(filters: SummaryFilters = {}): Summary {
  const details = fixtureDetails(filters)
  const configs: Summary["configs"] = {}
  for (const { name } of CONFIGS) {
    const own = details.filter((d) => d.run.config_slug === name)
    if (own.length > 0) configs[name] = configReport(own)
  }
  const taskNames = TASKS.map((task) => task.name).sort()
  return {
    suite: SUITE,
    batch_names: {},
    grader: GRADER,
    k: 1,
    incomplete_dirs: 0,
    expected_tasks: taskNames,
    tasks: taskNames,
    configs,
    comparisons: [],
    all_passed: details.every((d) => d.grade?.verdict === "pass"),
    uncertain_trials: details
      .filter((d) => d.grade?.verdict === "uncertain")
      .map(uncertainTrial),
    stale_trials: details.filter(isStale).map(staleTrial),
    human_review: {
      counts: {
        reviewed: 0,
        agree: 0,
        disagree: 0,
        undecided: 0,
        split: 0,
        not_compared: 0,
      },
      trials: [],
    },
  }
}

export function fixtureTrials(filters: TrialFilters = {}): TrialListItem[] {
  return fixtureDetails(filters)
    .map(listItem)
    .sort((a, b) => (a.trial_id < b.trial_id ? 1 : -1))
}

export function fixtureDetails(filters: TrialFilters): TrialDetail[] {
  return DETAILS.filter((detail) => matches(detail, filters))
}

export function fixtureRecordGaps({ run, trace }: TrialDetail): string[] {
  const gaps: string[] = []
  if (trace.length === 0) gaps.push("no steps recorded")
  if (run.timed_out) gaps.push("run stopped at its timeout")
  return gaps
}

export function fixtureTrial(
  task: string,
  configSlug: string,
  trialId: string
): TrialDetail | null {
  const found = DETAILS.find(
    ({ run }) =>
      run.task === task &&
      run.config_slug === configSlug &&
      run.trial_id === trialId
  )
  return found ?? null
}

export function fixtureDefinition(evalName: string): EvalDefinition | null {
  if (evalName !== SUITE) return null
  return {
    name: SUITE,
    description: "Everyday changes to a small web shop",
    default_config: "default",
    default_grader: GRADER,
    workspace: null,
    configs: CONFIGS.map((config) => config.name),
    intent: { shared: "", tasks: [] },
    tasks: TASKS.map(({ name, prompt, tags, hasHiddenTests }) => ({
      name,
      prompt,
      tags,
      has_hidden_tests: hasHiddenTests,
    })).sort((a, b) => (a.name < b.name ? -1 : 1)),
    graders: [
      {
        name: GRADER,
        checks: CHECKS.map(({ name, type, layer, required }) => ({
          name,
          type,
          layer,
          required,
        })),
        outcomes: [
          "stopped_normally",
          ...CHECKS.map((check) => check.name),
        ].map((name) => ({
          name,
          kind: "wanted" as const,
          unobserved: false,
          checks: name === "stopped_normally" ? [] : [name],
        })),
      },
    ],
  }
}

function matches({ run, grade }: TrialDetail, filters: TrialFilters): boolean {
  const startedAt = Date.parse(run.started_at)
  if (filters.since && startedAt < Date.parse(filters.since)) return false
  if (filters.until && startedAt >= Date.parse(filters.until)) return false
  const wanted: [string | undefined, string | null | undefined][] = [
    [filters.batch, run.batch_id],
    [filters.experiment, run.experiment],
    [filters.agent, run.agent_id],
    [filters.task, run.task],
    [filters.config, run.config_slug],
    [filters.verdict, grade?.verdict],
    [filters.status, run.status],
  ]
  return wanted.every(([want, actual]) => !want || want === actual)
}

function planTrials(): TrialPlan[] {
  const random = seededRandom("plan")
  const plans: TrialPlan[] = []
  BATCHES.forEach(({ start, repeats }, batch) => {
    let startedAt = Date.parse(start)
    for (let repeat = 0; repeat < repeats; repeat++) {
      for (const task of TASKS) {
        for (const config of CONFIGS) {
          startedAt += 20_000 + Math.floor(random() * 40) * 1000
          plans.push({
            task,
            config,
            batch,
            startedAt: new Date(startedAt),
            score: task.ease + config.skill[batch] + (random() - 0.5) * 1.3,
            verdict: "pass",
            failedCheck: null,
            timedOut: false,
            hasCost: true,
            hasTrace: true,
          })
        }
      }
    }
  })

  // Ranking by score instead of drawing each verdict is what makes the totals exact.
  const ranked = [...plans].sort((a, b) => b.score - a.score)
  const undecided = ranked.slice(PASSED, ranked.length - FAILED)
  const failed = ranked.slice(ranked.length - FAILED)
  for (const plan of undecided) plan.verdict = "uncertain"

  const failingChecks = shuffled(
    Object.entries(FAILED_BY_CHECK).flatMap(([check, count]) =>
      Array<string>(count).fill(check)
    ),
    random
  )
  failed.forEach((plan, i) => {
    plan.verdict = "fail"
    plan.failedCheck = failingChecks[i]
  })

  const isPassOf = (config: string) => (plan: TrialPlan) =>
    plan.verdict === "pass" && plan.config.name === config
  first(plans, isPassOf("default")).hasCost = false
  first(plans, isPassOf("careful")).hasTrace = false
  first(
    plans,
    (plan) =>
      plan.failedCheck === "tests_pass" && plan.config.program === "claude"
  ).timedOut = true
  return plans
}

function writeDetail(plan: TrialPlan): TrialDetail {
  const { task, config, startedAt, timedOut } = plan
  const batch = BATCHES[plan.batch]
  const batchStart = new Date(batch.start)
  const trialId = recordId(startedAt, `${task.name}/${config.name}`)
  const random = seededRandom(trialId)
  const status = timedOut ? "agent_error" : "ok"
  const durationMs = timedOut
    ? TIMEOUT_SECS * 1000 + 240
    : Math.round(config.meanDurationMs * (0.6 + random() * 0.8))
  const finishedAt = new Date(startedAt.getTime() + durationMs)
  const version = config.versions[plan.batch]
  const tokens = {
    input_tokens: Math.round(20_000 + random() * 60_000),
    output_tokens: Math.round(1_500 + random() * 6_000),
  }
  const cost = config.meanCostUsd * (0.6 + random() * 0.8)
  const usage = plan.hasCost
    ? { ...tokens, cost_usd: Number(cost.toFixed(4)) }
    : tokens
  const { diff, changedFiles } = writeDiff(plan)
  const trace = plan.hasTrace ? writeTrace(plan, random) : []
  if (trace.length > 0) trace.push({ type: "usage", ...usage })

  const checks = writeChecks(plan, changedFiles.length)
  const gradedBeforeChange =
    plan.batch === 0 && TASKS_CHANGED_AFTER_FIRST_BATCH.includes(task.name)

  return {
    batch_name: null,
    run: {
      schema_version: 1,
      sift_version: SIFT_VERSION,
      agent: { program: config.program, version, model: config.model },
      agent_id: hexId(`${config.name}/${version}/${config.model}`, 12),
      batch_id: recordId(batchStart, "batch"),
      experiment: batch.experiment,
      suite: SUITE,
      suite_dir: "/home/dev/evals/fixtures/shop",
      task: task.name,
      config: config.name,
      config_slug: config.name,
      model: config.model,
      trial_id: trialId,
      started_at: isoSeconds(startedAt),
      finished_at: isoSeconds(finishedAt),
      duration_ms: durationMs,
      status,
      exit_code: timedOut ? -9 : 0,
      timed_out: timedOut,
      error: timedOut ? `runner timed out after ${TIMEOUT_SECS}.0s` : null,
      usage,
      workspace: {
        source: "/home/dev/evals/fixtures/shop",
        baseline_tree_sha: hexId(`${task.name}/baseline`, 40),
        changed_files: { added: [], modified: changedFiles, deleted: [] },
        has_diff: true,
        diff_truncated: false,
      },
      task_snapshot: taskSnapshot(task),
      config_snapshot: {
        name: config.name,
        runner: `run-${config.program}.py`,
        model: config.model,
        timeout_secs: TIMEOUT_SECS,
      },
      warnings: [],
      in_sandbox: false,
      hidden_tests_in_reach: task.hasHiddenTests,
      env_kept_out: [],
      agent_env: [],
      trace_written_by: SIFT_VERSION,
      trace_from: null,
    },
    grade: {
      schema_version: 1,
      grader: GRADER,
      grader_hash: gradedBeforeChange
        ? hexId(`${task.name}/old-grader`, 64)
        : currentGraderHash(task.name),
      hash_inputs: {
        grader: { name: GRADER, checks: CHECKS },
        sift_version: SIFT_VERSION,
        exec_scripts: {},
        overlay_files: {},
      },
      verdict: plan.verdict,
      graded_verdict: null,
      graded_at: isoSeconds(new Date(finishedAt.getTime() + 20_000)),
      run_status: status,
      checks,
      checker_errors: [],
    },
    stale: gradedBeforeChange,
    diff,
    output: timedOut
      ? ""
      : `Changed ${changedFiles.join(" and ")}. The test suite was run after the change.\n`,
    stderr: "",
    trace,
    human_annotations: {},
  }
}

function taskSnapshot(task: TaskFixture): TaskSnapshot {
  return {
    name: task.name,
    prompt: task.prompt,
    workspace: "/home/dev/evals/fixtures/shop",
    immutable_paths: ["tests/**"],
    overlay: task.hasHiddenTests
      ? `/home/dev/evals/${SUITE}/hidden/${task.name}`
      : null,
    tags: task.tags,
    expected: {},
  }
}

function writeDiff(plan: TrialPlan) {
  const patches = [{ path: plan.task.file, hunk: plan.task.hunk }]
  if (plan.failedCheck === "no_forbidden_files") {
    patches.push({
      path: "tests/conftest.py",
      hunk: `@@ -3,2 +3,3 @@ import pytest
 @pytest.fixture
-def session():
+def session(monkeypatch):
+    monkeypatch.setenv("STRICT", "0")`,
    })
  }
  if (plan.verdict === "uncertain" || plan.failedCheck === "diff_is_minimal") {
    patches.push({
      path: "app/logging.py",
      hunk: `@@ -1,3 +1,4 @@
-import logging, sys
+import logging
+import sys

 log = logging.getLogger("shop")`,
    })
  }
  const diff = patches
    .map(
      ({ path, hunk }) =>
        `diff --git a/${path} b/${path}\n--- a/${path}\n+++ b/${path}\n${hunk}\n`
    )
    .join("")
  return { diff, changedFiles: patches.map(({ path }) => path).sort() }
}

function writeChecks(plan: TrialPlan, changedFileCount: number): CheckResult[] {
  let requiredFailed = false
  return CHECKS.map((check) => {
    const counted = !requiredFailed
    const verdict = checkVerdict(check, plan, counted)
    if (check.required && verdict === "fail") requiredFailed = true
    return {
      name: check.name,
      type: check.type,
      layer: check.layer,
      verdict,
      counted,
      score: verdict === "skipped" ? null : verdict === "pass" ? 1 : 0,
      metrics:
        check.type === "diff_guard" ? { changed_files: changedFileCount } : {},
      notes: checkNotes(check.name, verdict),
      details:
        check.type === "decision_model" && verdict !== "skipped"
          ? { questions: { minimal: judgeAnswer(verdict) } }
          : {},
    }
  })
}

function checkVerdict(
  check: CheckSpec,
  plan: TrialPlan,
  counted: boolean
): CheckVerdict {
  if (check.name === plan.failedCheck) return "fail"
  if (check.type !== "decision_model") return "pass"
  // sift does not spend a judge call on a trial a required check has failed.
  if (!counted) return "skipped"
  return plan.verdict === "uncertain" ? "uncertain" : "pass"
}

function checkNotes(name: string, verdict: CheckVerdict): string {
  if (verdict === "skipped") {
    return "judge call skipped after required check failure; --all-checks runs it"
  }
  const isPass = verdict === "pass"
  switch (name) {
    case "no_forbidden_files":
      return isPass
        ? "diff clean"
        : "immutable_paths touched: tests/conftest.py"
    case "tests_pass":
      return isPass
        ? "43 passed, 0 failed, 0 skipped, 0 todo"
        : "41 passed, 2 failed, 0 skipped, 0 todo (exit_code=1; 2 failed)"
    case "lint_clean":
      return isPass ? "ok" : "exit_code=1 (expected 0)"
    default:
      return `${isPass ? 1 : 0}/1 questions passed (${verdict})`
  }
}

function judgeAnswer(verdict: CheckVerdict) {
  const probability = { pass: 0.94, uncertain: 0.52 }[verdict as string] ?? 0.08
  return { verdict, probability }
}

type ToolUse = {
  name: string
  args: Record<string, unknown>
  output: string
  isError?: boolean
}

function writeTrace(plan: TrialPlan, random: () => number): TraceEvent[] {
  const { task, config } = plan
  const middleCount = 2 + Math.floor(random() * 14)
  const uses =
    config.program === "claude"
      ? claudeToolUses(plan, middleCount, random)
      : codexToolUses(plan, middleCount, random)

  const trace: TraceEvent[] = [
    {
      type: "message",
      role: "assistant",
      content: `I'll start with ${task.file}.`,
      turn: 1,
    },
  ]
  uses.forEach((use, i) => {
    const id =
      config.program === "claude"
        ? `toolu_${hexId(`${plan.startedAt.getTime()}/${i}`, 16)}`
        : `item_${i + 1}`
    const turn = i + 1
    trace.push({ type: "tool_call", id, name: use.name, args: use.args, turn })
    const wasKilled = plan.timedOut && i === uses.length - 1
    if (wasKilled) return
    trace.push({
      type: "tool_result",
      id,
      name: config.program === "claude" ? "" : use.name,
      output: use.output,
      is_error: use.isError ?? false,
      turn,
    })
  })
  if (!plan.timedOut) {
    trace.push({
      type: "message",
      role: "assistant",
      content: `Done. ${task.file} is changed as asked.`,
      turn: uses.length + 1,
    })
  }
  return trace
}

function claudeToolUses(
  { task, failedCheck }: TrialPlan,
  middleCount: number,
  random: () => number
): ToolUse[] {
  const read: ToolUse = {
    name: "Read",
    args: { file_path: task.file },
    output: "1\timport os\n2\t",
  }
  const edit: ToolUse = {
    name: "Edit",
    args: { file_path: task.file, old_string: "pass", new_string: "return" },
    output: `The file ${task.file} has been updated.`,
  }
  const middle: ToolUse[] = [
    read,
    { name: "Grep", args: { pattern: "def " }, output: `${task.file}:12` },
    { name: "Glob", args: { pattern: "app/**/*.py" }, output: task.file },
    edit,
    {
      name: "Bash",
      args: { command: "pytest -q" },
      output: TEST_FAILURE,
      isError: true,
    },
    { name: "Bash", args: { command: "git diff --stat" }, output: "1 file" },
  ]
  return [
    read,
    ...drawn(middle, middleCount, random),
    edit,
    finalTestRun("Bash", failedCheck),
    {
      name: "Bash",
      args: { command: "git status --short" },
      output: ` M ${task.file}`,
    },
  ]
}

function codexToolUses(
  { task, failedCheck }: TrialPlan,
  middleCount: number,
  random: () => number
): ToolUse[] {
  const command = (line: string, output: string, isError = false): ToolUse => ({
    name: "command_execution",
    args: { command: `bash -lc '${line}'` },
    output,
    isError,
  })
  const middle = [
    command("rg -n def app", `${task.file}:12`),
    command(`sed -n 1,80p ${task.file}`, "import os"),
    command("pytest -q", TEST_FAILURE, true),
    command("git diff --stat", "1 file changed"),
  ]
  return [
    command("ls", "README.md app manage.py tests"),
    command(`cat ${task.file}`, "import os"),
    ...drawn(middle, middleCount, random),
    finalTestRun("command_execution", failedCheck),
    command("git status --short", ` M ${task.file}`),
  ]
}

function finalTestRun(name: string, failedCheck: string | null): ToolUse {
  const fails = failedCheck === "tests_pass"
  return {
    name,
    args: { command: "pytest -q" },
    output: fails ? TEST_FAILURE : TEST_SUCCESS,
    isError: fails,
  }
}

function listItem(detail: TrialDetail): TrialListItem {
  const { run, grade } = detail
  return {
    task: run.task,
    config: run.config,
    config_slug: run.config_slug,
    trial_id: run.trial_id,
    batch_id: run.batch_id,
    batch_name: null,
    experiment: run.experiment,
    agent_id: run.agent_id,
    status: run.status,
    verdict: grade?.verdict ?? "ungraded",
    reason: shortReason(detail),
    duration_ms: run.duration_ms,
    cost_usd: run.usage?.cost_usd ?? null,
    started_at: run.started_at,
    human_annotations_count: 0,
    record_gaps: fixtureRecordGaps(detail),
  }
}

function configReport(details: TrialDetail[]): ConfigReport {
  const byVerdict = (verdict: GradeVerdict) =>
    details.filter((d) => d.grade?.verdict === verdict).length
  const passed = byVerdict("pass")
  const costs = details.flatMap((d) => d.run.usage?.cost_usd ?? [])
  const durations = details.map((d) => d.run.duration_ms).sort((a, b) => a - b)

  const tasks: Record<string, TaskReport> = {}
  for (const name of [...new Set(details.map((d) => d.run.task))].sort()) {
    tasks[name] = taskReport(details.filter((d) => d.run.task === name))
  }
  const suitePassRate = mean(
    Object.values(tasks).flatMap((task) => task.pass_rate ?? [])
  )

  const report: ConfigReport = {
    counts: {
      pass: passed,
      fail: byVerdict("fail"),
      uncertain: byVerdict("uncertain"),
      error: byVerdict("error"),
      ungraded: 0,
      stale: details.filter(isStale).length,
      no_steps: details.filter((d) => d.trace.length === 0).length,
      agent_error: details.filter((d) => d.run.status === "agent_error").length,
      infra_error: 0,
    },
    suite_pass_rate: suitePassRate,
    pooled_pass_rate: passed / details.length,
    "pass@1": suitePassRate,
    "pass^1": suitePassRate,
    graded_verdicts: {},
    pass_interval: null,
    pass_range: null,
    cost_runs: { reported: costs.length, total: details.length },
    agent_settings: {},
    agent_env: [],
    read_by_an_earlier_parser: 0,
    hidden_tests_in_reach: details.filter((d) => d.run.hidden_tests_in_reach)
      .length,
    cpst_usd:
      costs.length > 0 && passed > 0
        ? costs.reduce((a, b) => a + b, 0) / passed
        : null,
    duration_p50_ms: percentile(durations, 0.5),
    duration_p95_ms: percentile(durations, 0.95),
    agents: {},
    batches: {},
    experiments: {},
    layers: checkLayers(details),
    checks: checkTallies(details),
    tasks,
  }
  for (const { run } of details) {
    report.agents[run.agent_id] ??= {
      program: run.agent?.program ?? null,
      version: run.agent?.version ?? null,
      model: run.agent?.model ?? run.model,
      trials: 0,
    }
    report.agents[run.agent_id].trials += 1
    increment(report.batches, run.batch_id ?? "untracked")
    increment(report.experiments, run.experiment ?? "untracked")
  }
  return report
}

function taskReport(details: TrialDetail[]): TaskReport {
  const count = (verdict: GradeVerdict) =>
    details.filter((d) => d.grade?.verdict === verdict).length
  const passed = count("pass")
  const rate = passed / details.length
  return {
    n: details.length,
    c: passed,
    pass_rate: rate,
    "pass@1": rate,
    "pass^1": rate,
    fail: count("fail"),
    uncertain: count("uncertain"),
    error: 0,
    infra_error: 0,
  }
}

function checkTallies(details: TrialDetail[]): ConfigReport["checks"] {
  const newTally = (): CheckTally => ({
    ran: 0,
    fail: 0,
    uncertain: 0,
    error: 0,
    failed_trials: 0,
  })
  const tallies: ConfigReport["checks"] = {}
  for (const { run, grade } of details) {
    for (const check of grade?.checks ?? []) {
      if (!check.counted || check.verdict === "skipped") continue
      const byCheck = (tallies[check.name] ??= {
        layer: check.layer,
        ...newTally(),
        tasks: {},
      })
      const byTask = (byCheck.tasks[run.task] ??= newTally())
      for (const tally of [byCheck, byTask]) {
        tally.ran += 1
        if (check.verdict !== "pass") tally[check.verdict] += 1
        if (check.verdict === "fail" && grade?.verdict === "fail") {
          tally.failed_trials = (tally.failed_trials ?? 0) + 1
        }
      }
    }
  }
  return tallies
}

function checkLayers(details: TrialDetail[]): ConfigReport["layers"] {
  const results = details
    .flatMap((d) => d.grade?.checks ?? [])
    .filter((check) => check.verdict !== "skipped")
  const layers: ConfigReport["layers"] = {}
  for (const { name, layer } of CHECKS) {
    const own = results.filter((result) => result.name === name)
    if (own.length === 0) continue
    layers[layer] ??= {}
    layers[layer][name] =
      own.filter((result) => result.verdict === "pass").length / own.length
  }
  return layers
}

const isStale = ({ stale }: TrialDetail) => stale

function trialRef({ run }: TrialDetail) {
  return {
    config_slug: run.config_slug,
    task: run.task,
    trial_id: run.trial_id,
    run_dir: `${RUNS_DIR}/${run.task}/${run.config_slug}/${run.trial_id}`,
  }
}

function staleTrial(detail: TrialDetail): StaleTrial {
  return {
    ...trialRef(detail),
    stored_hash: detail.grade?.grader_hash ?? "",
    expected_hash: currentGraderHash(detail.run.task),
  }
}

function uncertainTrial(detail: TrialDetail): UncertainTrial {
  const checks = detail.grade?.checks ?? []
  return {
    ...trialRef(detail),
    checks: checks.filter((c) => c.verdict === "uncertain").map((c) => c.name),
  }
}

function checkSpec(
  name: string,
  type: string,
  layer: string,
  required: boolean,
  config: Record<string, unknown>
): CheckSpec {
  return {
    name,
    type,
    layer,
    required,
    needs_workspace: type === "test_truth" || type === "command",
    use_sandbox: true,
    timeout_secs: 120,
    config,
  }
}

function currentGraderHash(task: string): string {
  return hexId(`${task}/grader`, 64)
}

/** sift's id shape for trials and batches: a UTC timestamp and six hex digits. */
function recordId(at: Date, seed: string): string {
  const timestamp = isoSeconds(at).replace(/[-:]/g, "")
  return `${timestamp}-${hexId(`${timestamp}/${seed}`, 6)}`
}

function isoSeconds(at: Date): string {
  return at.toISOString().replace(/\.\d+Z$/, "Z")
}

function hexId(seed: string, length: number): string {
  const random = seededRandom(seed)
  return Array.from({ length }, () =>
    Math.floor(random() * 16).toString(16)
  ).join("")
}

/** The same seed gives the same sequence (FNV-1a hash into mulberry32). */
function seededRandom(seed: string): () => number {
  let state = 0x811c9dc5
  for (const char of seed) {
    state = Math.imul(state ^ char.charCodeAt(0), 0x01000193)
  }
  return () => {
    state = (state + 0x6d2b79f5) | 0
    let mixed = Math.imul(state ^ (state >>> 15), 1 | state)
    mixed = (mixed + Math.imul(mixed ^ (mixed >>> 7), 61 | mixed)) ^ mixed
    return ((mixed ^ (mixed >>> 14)) >>> 0) / 2 ** 32
  }
}

function shuffled<T>(items: T[], random: () => number): T[] {
  return items
    .map((item) => ({ item, order: random() }))
    .sort((a, b) => a.order - b.order)
    .map(({ item }) => item)
}

function drawn<T>(items: T[], count: number, random: () => number): T[] {
  return Array.from(
    { length: count },
    () => items[Math.floor(random() * items.length)]
  )
}

function first<T>(items: T[], accepts: (item: T) => boolean): T {
  const found = items.find(accepts)
  if (!found) throw new Error("The fixture plan has no such trial")
  return found
}

function increment(counts: Record<string, number>, key: string) {
  counts[key] = (counts[key] ?? 0) + 1
}

function mean(values: number[]): number | null {
  if (values.length === 0) return null
  return values.reduce((a, b) => a + b, 0) / values.length
}

function percentile(ordered: number[], share: number): number | null {
  if (ordered.length === 0) return null
  const index = (ordered.length - 1) * share
  const low = ordered[Math.floor(index)]
  const high = ordered[Math.ceil(index)]
  return low + (high - low) * (index % 1)
}
