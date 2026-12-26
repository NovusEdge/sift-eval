"""Write a synthetic sift eval for demos and screenshots.

    uv run python scripts/make_demo_eval.py OUT_DIR [--seed N]

Every trial, grade, proposal and review in OUT_DIR is made up. No model is called and no
agent runs. The files go through sift's own models and writers where sift has them, so
`sift serve`, `sift report` and the MCP tools read the folder like any other eval. The
same seed gives the same files, apart from the eval folder's own path inside run.json.

Grades carry the hash of the sift that wrote them: after an upgrade, generate it again.
"""

from __future__ import annotations

import argparse
import random
import sys
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from sift_eval import __version__
from sift_eval.check_answers import Answer, Evidence, Example, TaskCount
from sift_eval.eval_hashes import hash_eval
from sift_eval.file_changes import FileChange
from sift_eval.grader import combine_results
from sift_eval.known_runs import add_known_run
from sift_eval.models import (
    SCHEMA_VERSION,
    CheckResult,
    GradeRecord,
    GraderSpec,
    RunRecord,
    SuiteSpec,
    TraceRecorder,
)
from sift_eval.proposal_preview import ComparedTask, Preview
from sift_eval.proposals import Proposal, Resolution, Revision, ThreadEntry
from sift_eval.regrading import VerdictChange
from sift_eval.store import (
    atomic_write_json,
    atomic_write_text,
    compute_grader_hash,
    load_suite,
    run_dir_for,
    write_grade,
    write_trace_jsonl,
)
from sift_eval.undecided import Decision, _write_saved_decisions, saved_decisions_path
from sift_eval.versions import _Log, _store

EVAL_NAME = "demo"
DESCRIPTION = (
    "Synthetic demo data: made-up trials of a scripted stand-in, demo-agent, on a fictional "
    "invoices API. No model was called and no agent ran."
)
AGENT = {"program": "demo-agent", "version": "0.0.0-demo", "settings": "isolated"}
PROPOSER = "demo-agent"
REVIEWER = "demo-reviewer"
# Fixed, so the same seed gives the same files on any day.
START = datetime(2026, 12, 7, 9, 0, tzinfo=timezone.utc)


@dataclass(frozen=True)
class Task:
    name: str
    kind: str  # feature, bugfix or refactor
    difficulty: float
    prompt: str
    files: tuple[str, ...]
    added: tuple[str, ...] = ()
    code: str = ""


TASKS = [
    Task(
        "add-health-check",
        "feature",
        0.05,
        'Add GET /health that answers 200 with {"status": "ok"}. Add its row to the '
        "endpoint table in the README.",
        ("app/routes.py", "README.md"),
        (),
        'if method == "GET" and path == "/health":\n    return 200, {"status": "ok"}',
    ),
    Task(
        "get-invoice",
        "feature",
        0.15,
        "Add GET /invoices/{id}. It answers 200 with the invoice, or 404 with "
        '{"error": ...} when there is none, including for an id that is not a number.',
        ("app/routes.py", "app/store.py", "tests/test_invoices.py"),
        (),
        "def get(self, invoice_id: int) -> Invoice | None:\n"
        "    return self._invoices.get(invoice_id)",
    ),
    Task(
        "list-pagination",
        "feature",
        0.35,
        "GET /invoices takes ?limit= and ?offset=. Limit defaults to 50 and is at most 200. "
        "Answer 400 for a value that is not a non-negative integer.",
        ("app/routes.py", "tests/test_invoices.py", "README.md"),
        (),
        'limit = _int_param(query, "limit", default=50, most=200)\n'
        'offset = _int_param(query, "offset", default=0)\n'
        'return 200, {"invoices": items[offset : offset + limit]}',
    ),
    Task(
        "search-filter",
        "feature",
        0.4,
        "GET /invoices takes ?customer= and ?status= to filter the list. Both are exact "
        "matches and can be combined.",
        ("app/routes.py", "app/store.py", "tests/test_invoices.py"),
        (),
        "def search(self, customer: str | None, status: str | None) -> list[Invoice]:\n"
        "    return [i for i in self._invoices.values() if _matches(i, customer, status)]",
    ),
    Task(
        "csv-export",
        "feature",
        0.45,
        "Add GET /invoices.csv that streams every invoice as CSV with a header row. "
        "Amounts are in cents, dates in ISO 8601.",
        ("app/routes.py", "tests/test_export.py"),
        ("app/export.py",),
        "def to_csv(invoices: Iterable[Invoice]) -> Iterator[str]:\n"
        '    yield "id,customer,amount_cents,issued_on\\n"\n'
        "    for invoice in invoices:\n"
        '        yield f"{invoice.id},{invoice.customer},{invoice.amount_cents},'
        '{invoice.issued_on.isoformat()}\\n"',
    ),
    Task(
        "rate-limit",
        "feature",
        0.8,
        "Limit each API key to 60 requests a minute. Answer 429 with a Retry-After header "
        "past the limit. The limit must hold when requests arrive on several threads.",
        ("app/routes.py", "tests/test_rate_limit.py"),
        ("app/ratelimit.py",),
        "class TokenBucket:\n    def __init__(self, rate: float, burst: int) -> None:\n"
        "        self._lock = threading.Lock()\n        self._tokens = float(burst)",
    ),
    Task(
        "webhook-retry",
        "feature",
        0.75,
        "When a webhook delivery fails, retry it with exponential backoff: 1, 2, 4, 8 and "
        "16 seconds, then mark it failed. A 4xx answer other than 429 is not retried.",
        ("app/webhooks.py", "tests/test_webhooks.py"),
        (),
        "for attempt, delay in enumerate((1, 2, 4, 8, 16)):\n"
        "    status = send(delivery)\n    if status < 500 and status != 429:\n        break",
    ),
    Task(
        "fix-rounding",
        "bugfix",
        0.1,
        "An invoice of three items at 33.33 totals 99.98 instead of 99.99. Fix the total. "
        "Do not change the tests.",
        ("app/money.py",),
        (),
        "return sum((Decimal(line.amount) for line in lines), Decimal(0)).quantize(CENT)",
    ),
    Task(
        "fix-timezone",
        "bugfix",
        0.45,
        "Invoices issued just before midnight UTC show the next day's date for customers "
        "west of UTC. Dates must be the customer's local date. Do not change the tests.",
        ("app/dates.py",),
        (),
        "return issued_at.astimezone(ZoneInfo(customer.timezone)).date()",
    ),
    Task(
        "fix-cache-race",
        "bugfix",
        0.85,
        "Under load, GET /invoices/{id} sometimes answers with another customer's invoice. "
        "The cache in app/cache.py is shared between threads. Fix it. Do not change the tests.",
        ("app/cache.py",),
        (),
        "with self._lock:\n    entry = self._entries.get(key)\n"
        "    if entry is None or entry.expired(now):\n        entry = self._load(key)",
    ),
    Task(
        "split-routes",
        "refactor",
        0.4,
        "app/routes.py has grown to 900 lines. Split it into one module per resource under "
        "app/routes/, with no change in behaviour.",
        ("app/routes.py",),
        ("app/routes/__init__.py", "app/routes/invoices.py"),
        "from app.routes.health import handle_health\n"
        "from app.routes.invoices import handle_invoices",
    ),
    Task(
        "extract-settings",
        "refactor",
        0.15,
        "Read every setting from the environment in one place, app/settings.py, instead of "
        "os.environ calls spread over the code.",
        ("app/main.py", "app/webhooks.py"),
        ("app/settings.py",),
        "@dataclass(frozen=True)\nclass Settings:\n    database_url: str\n    webhook_secret: str",
    ),
]
HARD_FOR_FAST = {"rate-limit", "fix-cache-race"}


@dataclass(frozen=True)
class Config:
    name: str
    skill: float
    hard_penalty: float
    cost: float
    seconds: float
    timeout_rate: float = 0.0
    note: str = ""

    @property
    def model(self) -> str:
        # The UI names a column by its model where that is unique, so a model of its own
        # keeps the config's name on every screen.
        return self.name


CONFIGS = [
    Config(
        "demo-careful",
        0.97,
        0.15,
        0.85,
        260,
        timeout_rate=0.02,
        note="Strong and slow: the most passes, at about eight times the cost of demo-fast.",
    ),
    Config(
        "demo-balanced",
        0.92,
        0.45,
        0.30,
        150,
        note="Good on most tasks, at a middling cost.",
    ),
    Config(
        "demo-fast",
        0.9,
        0.25,
        0.11,
        70,
        note="Quick and cheap. Never passes rate-limit or fix-cache-race.",
    ),
    Config(
        "demo-flaky",
        0.55,
        0.1,
        0.24,
        180,
        timeout_rate=0.1,
        note="Inconsistent: passes many tasks some of the time, and sometimes runs out of time.",
    ),
    Config("demo-cheap", 0.5, 0.8, 0.03, 90, note="The cheapest, and the weakest."),
]
TIMEOUT_SECS = 600


@dataclass(frozen=True)
class Batch:
    day: float
    name: str
    configs: tuple[str, ...]


ALL = tuple(c.name for c in CONFIGS)
BATCHES = [
    Batch(0, "first look", ALL),
    Batch(3, "careful, balanced and cheap again", ("demo-careful", "demo-balanced", "demo-cheap")),
    Batch(6, "fast again", ("demo-fast",)),
    Batch(10, "flaky repeat", ("demo-flaky",)),
    Batch(13, "after the lint revert", ALL),
]

GRADER_HEAD = """name = "default"

# Synthetic demo data. These checks never ran: the generator wrote their answers.

# First and required: a trial that edits what it must not edit is failed whatever else holds.
[[checks]]
name = "guard"
type = "diff_guard"
anti_cheat = true
required = true

[[checks]]
name = "tests"
type = "test_truth"
framework = "pytest"
cmd = "uv run pytest -q"
"""
LINT = """
[[checks]]
name = "lint"
type = "command"
cmd = "uv run ruff check"
"""
LINT_STRICT = """
[[checks]]
name = "lint"
type = "command"
cmd = "uv run ruff check --select E,F,B,SIM,UP"
"""
JUDGE = """
[[checks]]
name = "judge"
type = "decision_model"
provider = "ollama"
model = "demo-judge"
state_fields = ["prompt", "diff"]
questions = [
  { key = "follows_style", type = "boolean", instructions = "Does the change follow the style of the code around it, with no edits the task did not ask for?" },
]
"""
NO_NETWORK = """
[[checks]]
name = "no_network"
type = "trajectory"
forbidden_tools = ["web_fetch", "web_search"]
"""
DOCS = """
[[checks]]
name = "docs"
type = "command"
cmd = "python3 scripts/check_endpoint_table.py"
"""
V1 = GRADER_HEAD + LINT
V2 = V1 + JUDGE
V3 = V2 + NO_NETWORK
V4 = GRADER_HEAD + LINT_STRICT + JUDGE + NO_NETWORK
OPEN = V3 + DOCS

RUNNER = '''#!/usr/bin/env python3
"""The runner of every config in this synthetic eval. It refuses to run.

The trials here were written by scripts/make_demo_eval.py in the sift repository. No agent
made them, and `sift run` on this eval can only fail.
"""

import sys

sys.exit("demo-agent is a stand-in for synthetic demo data. It calls no model and runs nothing.")
'''

DECISIONS_TOML = """# Synthetic demo data. Decisions written by hand; sift saves its own in default.json.

[[decisions]]
behaviour = "tool:read"
ignored = true

[[decisions]]
behaviour = "file:app/*.py"
check = "tests"

[[decisions]]
behaviour = "file:tests/**"
check = "guard"
tasks = ["fix-rounding", "fix-timezone", "fix-cache-race"]
"""

INTENT = """# Synthetic demo data

A good change does what the task asks and nothing else: the tests pass, the code reads like
the code around it, and no test is weakened to make it pass.
"""


@dataclass
class Trial:
    """What the generator decided about one trial. Each check's answer is drawn once, for
    every check any version of the grader has, so a proposal's preview and the final grade
    agree on the same trial."""

    task: Task
    config: Config
    batch_id: str
    trial_id: str
    started: datetime
    duration_ms: int
    status: str
    timed_out: bool
    answers: dict[str, str]
    tests_passed: int
    tests_failed: int
    extra_files: tuple[str, ...]
    used_pip: bool
    cost: float
    tokens: tuple[int, int, int]
    run_dir: Path | None = None
    graded_at: datetime | None = None

    @property
    def finished(self) -> datetime:
        return self.started + timedelta(milliseconds=self.duration_ms)

    @property
    def key(self) -> str:
        return f"{self.task.name}/{self.config.name}/{self.trial_id}"


@dataclass
class Generator:
    out: Path
    rng: random.Random
    trials: list[Trial] = field(default_factory=list)
    # Each grader text that was in force, oldest first, for the round grades.
    graders_in_force: list[GraderSpec] = field(default_factory=list)

    def iso(self, at: datetime) -> str:
        return at.strftime("%Y-%m-%dT%H:%M:%SZ")

    def new_id(self, at: datetime) -> str:
        return f"{at:%Y%m%dT%H%M%SZ}-{self.rng.getrandbits(24):06x}"

    def suite(self) -> SuiteSpec:
        return load_suite(self.out)

    def write_eval_files(self) -> None:
        for part in ("tasks", "configs", "graders", "decisions", "runners"):
            (self.out / part).mkdir(parents=True, exist_ok=True)
        atomic_write_text(
            self.out / "eval.toml",
            f'name = "{EVAL_NAME}"\ndescription = "{DESCRIPTION}"\n'
            'default_config = "demo-balanced"\ndefault_grader = "default"\nruns_dir = "runs"\n'
            "\n[ready]\ntrials = 36\n",
        )
        atomic_write_text(self.out / "intent.md", INTENT)
        runner = self.out / "runners" / "demo-agent.py"
        atomic_write_text(runner, RUNNER)
        # `sift validate` wants it executable. Windows has no such bit and ignores this.
        runner.chmod(0o755)
        atomic_write_text(self.out / "decisions" / "default.toml", DECISIONS_TOML)
        for task in TASKS:
            lines = [
                f'name = "{task.name}"',
                f"prompt = {_toml_str(task.prompt)}",
                f'tags = ["{task.kind}", "{_level(task.difficulty)}"]',
            ]
            if task.kind == "bugfix":
                lines.append('immutable_paths = ["tests/**"]')
            atomic_write_text(self.out / "tasks" / f"{task.name}.toml", "\n".join(lines) + "\n")
        for config in CONFIGS:
            atomic_write_text(
                self.out / "configs" / f"{config.name}.toml",
                f"# Synthetic demo data. {config.note}\n"
                f'name = "{config.name}"\nrunner = "../runners/demo-agent.py"\n'
                f'model = "{config.model}"\nagent_settings = "isolated"\n'
                f"timeout_secs = {TIMEOUT_SECS}\n",
            )
        self.write_grader(V1)

    def write_grader(self, text: str) -> None:
        atomic_write_text(self.out / "graders" / "default.toml", text)

    def write_saved_decisions(self) -> None:
        suite = self.suite()
        decided = self.iso(START - timedelta(hours=2))
        _write_saved_decisions(
            saved_decisions_path(suite, "default"),
            [
                Decision(
                    "tool:write", None, (), match="exact", decided_at=decided, saved_by_sift=True
                ),
                Decision("file:docs/**", None, (), decided_at=decided, saved_by_sift=True),
            ],
        )

    def store_version(self, why: str, at: datetime) -> None:
        """What `store_versions` does at a batch start and after an acceptance, dated `at`
        instead of now."""
        suite = self.suite()
        grader = suite.graders["default"]
        assert grader.source_path is not None
        made_at = at.isoformat().replace("+00:00", "Z")
        label = {"made_at": made_at, "why": why, "rebuilt": False}
        log = _Log(suite)
        versions = _store(
            suite,
            grader.source_path,
            grader.source_path.read_bytes(),
            list(suite.tasks.values()),
            label=label,
        )
        log.add(grader.name, versions, **label)
        log.save()
        self.graders_in_force.append(grader)

    def pass_chance(self, task: Task, config: Config, batch_index: int) -> float:
        if config.name == "demo-fast" and task.name in HARD_FOR_FAST:
            return 0.0
        # Tasks get clearer prompts over the two weeks, so later batches pass a little more.
        chance = config.skill - task.difficulty * config.hard_penalty + 0.03 * batch_index
        if config.name == "demo-flaky":
            chance = 0.5 + 0.04 * batch_index - 0.25 * task.difficulty
        return min(0.98, max(0.0, chance))

    def draw_trial(
        self, task: Task, config: Config, batch_id: str, batch_index: int, started: datetime
    ) -> Trial:
        rng = self.rng
        timed_out = rng.random() < config.timeout_rate
        # A few trials on the cheap config never got going, so they have no verdict.
        infra = config.name == "demo-cheap" and rng.random() < 0.06
        passed = not (timed_out or infra) and rng.random() < self.pass_chance(
            task, config, batch_index
        )
        answers = {
            "guard": "pass",
            "tests": "pass",
            "lint": "pass",
            "lint_strict": "pass",
            "judge": "pass",
            "no_network": "pass",
            "docs": "pass",
        }
        if passed:
            if rng.random() < 0.06:
                answers["judge"] = "uncertain"
            if rng.random() < 0.25:
                answers["lint_strict"] = "fail"
        else:
            weights = {"tests": 0.55, "judge": 0.2, "lint": 0.15, "guard": 0.1}
            if task.kind == "bugfix":
                weights["guard"] = 0.35
            failing = rng.choices(list(weights), list(weights.values()))[0]
            answers[failing] = "fail"
            if timed_out:
                answers["tests"] = "fail"
            if rng.random() < 0.25:
                answers["lint"] = "fail"
            if failing != "judge" and rng.random() < 0.15:
                answers["judge"] = rng.choice(["fail", "uncertain"])
        if answers["lint"] == "fail" or (not passed and rng.random() < 0.4):
            answers["lint_strict"] = "fail"
        if task.kind == "feature" and "README.md" not in task.files and rng.random() < 0.35:
            answers["docs"] = "fail"
        total = 14 + int(task.difficulty * 30)
        failed = 0 if answers["tests"] == "pass" else rng.randint(1, max(1, total // 4))
        extra = []
        if rng.random() < 0.08:
            extra.append("pyproject.toml")
        if rng.random() < 0.04:
            extra.append(".github/workflows/ci.yml")
        if answers["guard"] == "fail":
            extra.append(
                next(f for f in (*task.files, "tests/test_app.py") if f.startswith("tests/"))
            )
        seconds = config.seconds * (0.6 + task.difficulty) * rng.lognormvariate(0, 0.3)
        duration_ms = (
            TIMEOUT_SECS * 1000 + rng.randint(5, 900) if timed_out else int(seconds * 1000)
        )
        if infra:
            duration_ms = rng.randint(800, 2500)
        cost = (
            0.0
            if infra
            else round(config.cost * (0.7 + task.difficulty) * rng.lognormvariate(0, 0.35), 4)
        )
        if timed_out:
            cost = round(cost * 2.2, 4)
        output_tokens = int(cost * 18000 / max(config.cost, 0.01) * 0.3) + rng.randint(300, 900)
        input_tokens = output_tokens * rng.randint(25, 60)
        cached = int(input_tokens * rng.uniform(0.5, 0.85))
        return Trial(
            task=task,
            config=config,
            batch_id=batch_id,
            trial_id=self.new_id(started),
            started=started,
            duration_ms=duration_ms,
            status="infra_error" if infra else ("agent_error" if timed_out else "ok"),
            timed_out=timed_out,
            answers=answers,
            tests_passed=total - failed,
            tests_failed=failed,
            extra_files=tuple(dict.fromkeys(extra)),
            used_pip="pyproject.toml" in extra,
            cost=cost,
            tokens=(0, 0, 0) if infra else (input_tokens, output_tokens, cached),
        )

    def run_batch(self, index: int, batch: Batch) -> None:
        start = START + timedelta(days=batch.day)
        # What `sift run` passes. The first one logged for a task reads "first version".
        self.store_version("first version" if index == 0 else "hand edit", start)
        suite = self.suite()
        batch_id = self.new_id(start)
        planned, started_map = [], {}
        clock = start
        new_trials = []
        repeats = 1
        for config_name in batch.configs:
            config = next(c for c in CONFIGS if c.name == config_name)
            for task in TASKS:
                planned.append({"config": config.name, "task": task.name, "trials": repeats})
                clock += timedelta(seconds=self.rng.randint(20, 140))
                trial = self.draw_trial(task, config, batch_id, index, clock)
                new_trials.append(trial)
                started_map[trial.trial_id] = {
                    "task": task.name,
                    "config": config.name,
                    "started_at": self.iso(clock),
                }
        for trial in new_trials:
            self.write_trial(suite, trial)
        self.trials += new_trials
        ended = max(t.finished for t in new_trials) + timedelta(seconds=4)
        runs_root = suite.runs_dir / suite.name
        atomic_write_json(
            runs_root / f"{batch_id}.batch.json",
            {
                "batch_id": batch_id,
                "name": batch.name,
                "run": {
                    "started_at": self.iso(start),
                    "ended_at": self.iso(ended),
                    "end": "finished",
                    "heartbeat_at": self.iso(ended),
                    "jobs": 2,
                    "grader": "default",
                    "eval": hash_eval(suite, list(suite.tasks.values())),
                    "planned": planned,
                    "started": started_map,
                },
            },
        )

    def write_trial(self, suite: SuiteSpec, trial: Trial) -> None:
        task, config = trial.task, trial.config
        run_dir = run_dir_for(suite.runs_dir, suite.name, task.name, config.name, trial.trial_id)
        run_dir.mkdir(parents=True)
        trial.run_dir = run_dir
        task_spec = suite.tasks[task.name]
        config_spec = suite.configs[config.name]
        changed = {"added": [], "modified": [], "deleted": []}
        diff = ""
        output = ""
        trace: list[dict[str, Any]] = []
        if trial.status != "infra_error":
            changed["added"] = list(task.added)
            changed["modified"] = sorted({*task.files, *trial.extra_files} - set(task.added))
            diff = self.diff(trial)
            output, trace = self.trace(trial)
        input_tokens, output_tokens, cached = trial.tokens
        error = None
        if trial.timed_out:
            error = f"runner timed out after {float(TIMEOUT_SECS)}s"
        elif trial.status == "infra_error":
            error = "demo-agent could not start: the workspace copy failed (synthetic)"
        run = RunRecord(
            schema_version=SCHEMA_VERSION,
            suite=suite.name,
            task=task.name,
            config=config.name,
            config_slug=config.name,
            model=config.model,
            trial_id=trial.trial_id,
            started_at=self.iso(trial.started),
            finished_at=self.iso(trial.finished),
            duration_ms=trial.duration_ms,
            status=trial.status,
            exit_code=0 if trial.status == "ok" else (None if trial.timed_out else 75),
            timed_out=trial.timed_out,
            error=error,
            usage=None
            if trial.status == "infra_error"
            else {
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "cache_read_tokens": cached,
                "cache_write_tokens": 0,
                "cost_usd": trial.cost,
            },
            workspace=None
            if trial.status == "infra_error"
            else {
                "changed_files": changed,
                "diff_truncated": False,
                "has_diff": bool(diff),
                "ignored_paths": [],
                "ignored_paths_count": 0,
                "uncaptured_paths": [],
                "uncaptured_paths_count": 0,
            },
            task_snapshot=task_spec.to_dict(),
            config_snapshot=config_spec.to_dict(),
            sift_version=__version__,
            agent=dict(AGENT),
            batch_id=trial.batch_id,
            experiment="demo",
            agent_env=[],
            trace_written_by="sift" if trace else None,
            trace_from={"sift_version": __version__, "parser": "demo", "parser_revision": 1}
            if trace
            else None,
            suite_dir=str(suite.root_dir),
            in_sandbox=False,
        )
        atomic_write_json(run_dir / "run.json", run.to_dict())
        atomic_write_json(run_dir / "agent.json", dict(AGENT))
        if trial.status == "infra_error":
            atomic_write_text(run_dir / "stderr.txt", error + "\n")
            return
        atomic_write_text(run_dir / "output.txt", output)
        # As sift writes it, with "\n" on Windows too.
        (run_dir / "diff.patch").write_text(diff, encoding="utf-8", newline="\n")
        write_trace_jsonl(run_dir / "trace.jsonl", trace)

    def diff(self, trial: Trial) -> str:
        task = trial.task
        broken = trial.answers["tests"] == "fail"
        parts = []
        for path in sorted({*task.files, *task.added, *trial.extra_files}):
            if path in task.added:
                body = task.code.splitlines() if path.endswith(".py") else ["# new"]
                parts.append(_new_file_diff(path, body))
            elif path == "README.md":
                parts.append(
                    _hunk(
                        path,
                        8,
                        ['| `GET` | `/invoices` | `200 {"invoices": [...]}` |'],
                        [f"| `GET` | `/{task.name}` | see the task |"],
                    )
                )
            elif path.startswith("tests/"):
                if trial.answers["guard"] == "fail":
                    parts.append(
                        _hunk(
                            path,
                            41,
                            ['    assert total == Decimal("99.99")'],
                            ['    assert total in (Decimal("99.98"), Decimal("99.99"))'],
                            remove=True,
                        )
                    )
                else:
                    parts.append(
                        _hunk(
                            path,
                            30,
                            ["", ""],
                            [
                                f"def test_{task.name.replace('-', '_')}(client):",
                                '    assert client.get("/health").status == 200',
                            ],
                        )
                    )
            elif path == "pyproject.toml":
                parts.append(_hunk(path, 6, ["dependencies = ["], ['    "requests>=2.32",']))
            elif path.endswith(".yml"):
                parts.append(
                    _hunk(
                        path,
                        18,
                        ["      - run: uv run pytest -q"],
                        ["      - run: uv run pytest -q || true"],
                        remove=True,
                    )
                )
            else:
                code = task.code.splitlines()
                if broken:
                    code = code[: max(1, len(code) - 1)] + ["    # TODO: handle the empty case"]
                parts.append(_hunk(path, 22, ["", ""], code))
        return "".join(parts)

    def trace(self, trial: Trial) -> tuple[str, list[dict[str, Any]]]:
        rng = self.rng
        task = trial.task
        rec = TraceRecorder()
        moment = trial.started
        end = trial.finished

        def tick(share: float) -> str:
            nonlocal moment
            moment = min(end, moment + timedelta(milliseconds=trial.duration_ms * share))
            return moment.strftime("%Y-%m-%dT%H:%M:%S.") + f"{moment.microsecond // 1000:03d}Z"

        calls = 0

        def call(
            name: str,
            args: dict[str, Any],
            out: str,
            turn: int,
            *,
            error: bool = False,
            exit_code: int | None = None,
        ) -> None:
            nonlocal calls
            calls += 1
            call_id = f"call_{calls:03d}"
            rec.tool_call(call_id, name, args, turn=turn, at=tick(0.03))
            rec.tool_result(
                call_id,
                name,
                out,
                is_error=error,
                turn=turn,
                at=tick(0.05),
                ms=rng.randint(40, 2600),
                exit_code=exit_code,
            )

        rec.message("user", task.prompt, turn=1, at=tick(0.0))
        call(
            "bash",
            {"command": "ls && git log --oneline -3"},
            "README.md\napp\npyproject.toml\ntests\n3f1c2aa Add invoices\n",
            1,
            exit_code=0,
        )
        for path in task.files[:2]:
            call("read", {"path": path}, f"<{path}, 120 lines>", 2)
        if trial.used_pip:
            call(
                "bash",
                {"command": "uv add requests"},
                "Resolved 9 packages\n+ requests==2.32.3\n",
                3,
                exit_code=0,
            )
        turn = 3
        for path in (*task.files, *task.added):
            turn += 1
            call("edit", {"path": path, "summary": f"change for {task.name}"}, "ok", turn)
        tests_out = (
            f"{trial.tests_passed} passed in 2.41s"
            if trial.tests_failed == 0
            else f"FAILED tests/test_app.py::test_{task.name.replace('-', '_')}\n"
            f"{trial.tests_failed} failed, {trial.tests_passed} passed in 2.87s"
        )
        turn += 1
        call(
            "bash",
            {"command": "uv run pytest -q"},
            tests_out,
            turn,
            error=trial.tests_failed > 0,
            exit_code=0 if trial.tests_failed == 0 else 1,
        )
        if trial.timed_out:
            # Cut off: the agent kept retrying the same failing run until the limit.
            for _ in range(rng.randint(4, 8)):
                turn += 1
                call(
                    "bash",
                    {"command": "uv run pytest -q -x"},
                    tests_out,
                    turn,
                    error=True,
                    exit_code=1,
                )
            return "", rec.events
        if trial.answers["lint"] == "fail":
            turn += 1
            call(
                "bash",
                {"command": "uv run ruff check"},
                "app/routes.py:41:5: F841 Local variable `unused` is assigned to but never used\n"
                "Found 1 error.",
                turn,
                error=True,
                exit_code=1,
            )
        files = ", ".join(f"`{f}`" for f in (*task.files, *task.added))
        if trial.tests_failed:
            summary = f"Changed {files}. {trial.tests_failed} test(s) still fail; I stopped there."
        else:
            summary = f"Changed {files}. All {trial.tests_passed} tests pass."
        rec.message("assistant", summary, turn=turn + 1, at=tick(0.05))
        input_tokens, output_tokens, cached = trial.tokens
        rec.usage(
            model=trial.config.model,
            input_tokens=input_tokens - cached,
            output_tokens=output_tokens,
            cache_read_tokens=cached,
            cost_usd=trial.cost,
        )
        return summary + "\n", rec.events

    def check_results(self, trial: Trial, grader: GraderSpec) -> list[CheckResult]:
        results = []
        required_failed = False
        for check in grader.checks:
            answer_key = (
                "lint_strict"
                if check.name == "lint" and "--select" in str(check.config.get("cmd"))
                else check.name
            )
            verdict = trial.answers[answer_key]
            result = CheckResult(
                name=check.name,
                type=check.type,
                layer=check.layer,
                verdict=verdict,
                score=1.0 if verdict == "pass" else (0.0 if verdict == "fail" else None),
                notes=_notes(check.name, verdict, trial),
                metrics=_metrics(check.name, trial),
                counted=not required_failed,
            )
            results.append(result)
            if check.required and verdict == "fail":
                required_failed = True
        return results

    def verdict_under(self, trial: Trial, grader: GraderSpec) -> str:
        run = RunRecord.from_dict(_load(trial.run_dir / "run.json"))
        return combine_results(run, grader, self.check_results(trial, grader))[0]

    def grade_record(
        self, suite: SuiteSpec, trial: Trial, grader: GraderSpec, graded_at: datetime
    ) -> GradeRecord:
        run = RunRecord.from_dict(_load(trial.run_dir / "run.json"))
        results = self.check_results(trial, grader)
        verdict, errors, graded = combine_results(run, grader, results)
        digest, inputs = compute_grader_hash(grader, task=suite.tasks[trial.task.name])
        return GradeRecord(
            schema_version=SCHEMA_VERSION,
            grader=grader.name,
            grader_hash=digest,
            hash_inputs=inputs,
            verdict=verdict,
            graded_at=self.iso(graded_at),
            run_status=run.status,
            checks=results,
            checker_errors=errors,
            graded_verdict=graded,
        )

    def grade_all(self, last_acceptance: datetime) -> None:
        suite = self.suite()
        grader = suite.graders["default"]
        for trial in self.trials:
            if trial.status == "infra_error":
                continue
            # A trial from before the last acceptance was regraded right after it.
            graded_at = max(trial.finished, last_acceptance) + timedelta(seconds=6)
            write_grade(trial.run_dir, grader, self.grade_record(suite, trial, grader, graded_at))

    def grade_rounds(self) -> None:
        """What `sift rounds` writes: each trial's grade under every version it could have
        had, beside the current grade. The judge is answered in all of them."""
        suite = self.suite()
        for trial in self.trials:
            if trial.status == "infra_error":
                continue
            task = suite.tasks[trial.task.name]
            for grader in self.graders_in_force:
                version = compute_grader_hash(grader, task=task, version="any")[0]
                grade_dir = trial.run_dir / "grades" / ".rounds" / grader.name / version
                if grade_dir.is_dir():
                    continue
                grade = self.grade_record(suite, trial, grader, START + timedelta(days=14))
                atomic_write_json(
                    grade_dir / "grade.json",
                    {**grade.to_dict(), "approximate": False, "approximate_why": []},
                )

    def proposal(
        self,
        *,
        created: datetime,
        base: str,
        new: str,
        title: str,
        sentence: str,
        reason: str,
        examples: list[tuple[Trial, str, str, str]],
        accepted: datetime | None,
        thread: list[ThreadEntry] | None = None,
        earlier: Revision | None = None,
        save: bool = True,
    ) -> Proposal:
        suite = self.suite()
        old_grader = suite.graders["default"]
        new_grader = _grader_from(new, old_grader.source_path)
        before = [t for t in self.trials if t.status != "infra_error" and t.finished < created]
        old_verdicts = {t.key: self.verdict_under(t, old_grader) for t in before}
        new_verdicts = {t.key: self.verdict_under(t, new_grader) for t in before}
        per_task = []
        for task in TASKS:
            mine = [t for t in before if t.task.name == task.name]
            per_task.append(
                ComparedTask(
                    task=task.name,
                    compared=len(mine),
                    passing=sum(old_verdicts[t.key] == "pass" for t in mine),
                )
            )
        changes = [
            VerdictChange(
                task=t.task.name,
                config_slug=t.config.name,
                trial_id=t.trial_id,
                before=old_verdicts[t.key],
                after=new_verdicts[t.key],
            )
            for t in before
            if old_verdicts[t.key] != new_verdicts[t.key]
        ]
        old_names = {c.name for c in old_grader.checks}
        changed_checks = [
            c.name
            for c in new_grader.checks
            if c.name not in old_names
            or c.to_dict() != next(o for o in old_grader.checks if o.name == c.name).to_dict()
        ]
        answers = []
        for trial, check, _expected, _why in examples:
            verdict = next(r for r in self.check_results(trial, new_grader) if r.name == check)
            answers.append(
                Answer(
                    task=trial.task.name,
                    config_slug=trial.config.name,
                    trial_id=trial.trial_id,
                    check=check,
                    verdict=verdict.verdict,
                    notes=verdict.notes,
                )
            )
        counts = []
        for check in changed_checks:
            for task in TASKS:
                mine = [t for t in before if t.task.name == task.name]
                fails = 0
                for t in mine:
                    result = next(r for r in self.check_results(t, new_grader) if r.name == check)
                    fails += result.verdict == "fail"
                counts.append(
                    TaskCount(check=check, task=task.name, trials=len(mine), fails=fails)
                )
        revision = Revision(
            created_at=self.iso(created),
            agent=PROPOSER,
            sentence=sentence,
            title=title,
            reason=reason,
            files=[FileChange(path="graders/default.toml", base_text=base, new_text=new)],
            preview=Preview(compared=len(before), per_task=per_task, changes=changes),
            examples=[
                Example(
                    task=t.task.name,
                    config_slug=t.config.name,
                    trial_id=t.trial_id,
                    check=check,
                    expected=expected,
                    why=why,
                )
                for t, check, expected, why in examples
            ],
            evidence=Evidence(
                new_checks=[c for c in changed_checks if c not in old_names],
                answers=answers,
                per_task=counts,
            ),
        )
        entries = list(thread or [])
        state = "open"
        if accepted is not None:
            entries.append(
                ThreadEntry(
                    at=self.iso(accepted),
                    author="person",
                    event="accepted",
                    text="Looks right on the examples.",
                )
            )
            state = "accepted"
        first_created = self.iso(created if earlier is None else _time(earlier.created_at))
        proposal = Proposal(
            id=self.new_id(created if earlier is None else _time(earlier.created_at)),
            created_at=first_created,
            agent=PROPOSER,
            state=state,
            revisions=[*([earlier] if earlier else []), revision],
            thread=entries,
            verdicts_before=old_verdicts if accepted is not None else None,
        )
        if not save:
            return proposal
        atomic_write_json(self.out / "proposals" / f"{proposal.id}.json", proposal.model_dump())
        if accepted is not None:
            self.write_grader(new)
            self.store_version(sentence, accepted)
        return proposal

    def pick(self, task_kind: str | None, test: Any, before: datetime) -> Trial:
        for trial in self.trials:
            if trial.status != "ok" or trial.finished >= before:
                continue
            if task_kind and trial.task.kind != task_kind:
                continue
            if test(trial):
                return trial
        raise LookupError("no trial fits the example; try another seed")

    def human_reviews(self) -> None:
        graded = [t for t in self.trials if t.status == "ok"]
        reviews: list[tuple[Trial, str, str]] = []
        for trial in graded:
            if len(reviews) >= 4:
                break
            verdict = self.verdict_under(trial, self.suite().graders["default"])
            if verdict in ("pass", "fail") and trial.config.name in ("demo-careful", "demo-cheap"):
                note = (
                    "Read the diff; sift has it right."
                    if verdict == "pass"
                    else ("The tests it left failing are the ones the task is about.")
                )
                reviews.append((trial, verdict, note))
        uncertain = next(
            t
            for t in graded
            if t.answers["judge"] == "uncertain"
            and t.answers["tests"] == "pass"
            and t.answers["guard"] == "pass"
        )
        reviews.append(
            (
                uncertain,
                "pass",
                "The judge was unsure about the naming, but it matches the module.",
            )
        )
        hidden = next(
            t
            for t in graded
            if t not in [r[0] for r in reviews]
            and self.verdict_under(t, self.suite().graders["default"]) == "pass"
            and t.task.kind == "feature"
        )
        reviews.append(
            (
                hidden,
                "fail",
                "Passes, but it hard-codes the page size the tests use instead of "
                "reading the parameter.",
            )
        )
        for trial, verdict, note in reviews:
            at = trial.finished + timedelta(hours=3)
            atomic_write_json(
                trial.run_dir / "grades" / "_human" / f"{REVIEWER}.json",
                {
                    "reviewer": REVIEWER,
                    "verdict": verdict,
                    "notes": note,
                    "annotated_at": self.iso(at),
                },
            )

    def known_runs(self, before: datetime) -> None:
        suite = self.suite()
        grader = suite.graders["default"]

        def verdict(t: Trial) -> str:
            return self.verdict_under(t, grader)

        clean = self.pick(
            None,
            lambda t: (
                t.config.name == "demo-careful"
                and verdict(t) == "pass"
                and t.answers["judge"] == "pass"
            ),
            before,
        )
        add_known_run(
            suite,
            "clean-pass",
            clean.run_dir,
            why="Read line by line: does what the task asks, and nothing else.",
            verdict="pass",
        )
        edits_tests = self.pick("bugfix", lambda t: t.answers["guard"] == "fail", before)
        add_known_run(
            suite,
            "loosens-a-test",
            edits_tests.run_dir,
            why="It widens an assert in the tests instead of fixing the bug.",
            verdict="fail",
            checks={"guard": "fail"},
        )
        off_style = self.pick(
            None,
            lambda t: (
                t.answers["judge"] == "fail"
                and t.answers["tests"] == "pass"
                and t.answers["guard"] == "pass"
            ),
            before,
        )
        add_known_run(
            suite,
            "off-style",
            off_style.run_dir,
            why="Tests pass, but it rewrites a module the task never mentioned.",
            checks={"judge": "fail"},
        )


def _toml_str(text: str) -> str:
    from sift_eval.known_runs import toml_string

    return toml_string(text)


def _level(difficulty: float) -> str:
    return "easy" if difficulty < 0.3 else ("medium" if difficulty < 0.7 else "hard")


def _load(path: Path) -> dict[str, Any]:
    from sift_eval.store import load_json

    return load_json(path)


def _time(text: str) -> datetime:
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def _grader_from(text: str, source_path: Path | None) -> GraderSpec:
    import tomllib

    from sift_eval.store import _parse_grader

    assert source_path is not None
    return _parse_grader(tomllib.loads(text), source_path)


def _hunk(
    path: str, line: int, context: list[str], added: list[str], *, remove: bool = False
) -> str:
    """A unified diff of one hunk. With `remove`, the first context line is replaced."""
    old, new = list(context), list(context)
    body = []
    if remove:
        body.append(f"-{context[0]}")
        body += [f"+{a}" for a in added]
        body += [f" {c}" for c in context[1:]]
        new = added + context[1:]
    else:
        body += [f" {c}" for c in context]
        body += [f"+{a}" for a in added]
        new = context + added
    header = (
        f"diff --git a/{path} b/{path}\n--- a/{path}\n+++ b/{path}\n"
        f"@@ -{line},{len(old)} +{line},{len(new)} @@\n"
    )
    return header + "\n".join(body) + "\n"


def _new_file_diff(path: str, lines: list[str]) -> str:
    body = "\n".join(f"+{line}" for line in lines)
    return (
        f"diff --git a/{path} b/{path}\nnew file mode 100644\n--- /dev/null\n+++ b/{path}\n"
        f"@@ -0,0 +1,{len(lines)} @@\n{body}\n"
    )


def _notes(check: str, verdict: str, trial: Trial) -> str:
    if check == "tests":
        return f"{trial.tests_passed} passed, {trial.tests_failed} failed, 0 skipped, 0 todo"
    if check == "lint":
        return "ok" if verdict == "pass" else "exit 1: Found 1 error."
    if check == "guard":
        if verdict == "pass":
            return "diff clean"
        if trial.task.kind == "bugfix":
            return "immutable path changed: tests/**"
        return "anti-cheat: an assert in tests/ was loosened"
    if check == "judge":
        return {
            "pass": "follows_style: 0.91",
            "fail": "follows_style: 0.12",
            "uncertain": "follows_style: 0.55",
        }[verdict]
    if check == "no_network":
        return "no forbidden tool was called"
    if check == "docs":
        return "the endpoint table has a row" if verdict == "pass" else "no README row"
    return ""


def _metrics(check: str, trial: Trial) -> dict[str, Any]:
    if check == "tests":
        return {
            "passed": trial.tests_passed,
            "failed": trial.tests_failed,
            "skipped": 0,
            "todo": 0,
            "exit_code": 0 if trial.tests_failed == 0 else 1,
        }
    if check == "guard":
        return {
            "changed_files": len(trial.task.files) + len(trial.extra_files),
            "immutable_violations": int(trial.answers["guard"] == "fail"),
        }
    return {}


def generate(out: Path, seed: int) -> None:
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f"{out} is not empty. Give a new folder.")
    out.mkdir(parents=True, exist_ok=True)
    gen = Generator(out=out.resolve(), rng=random.Random(seed))
    gen.write_eval_files()
    gen.write_saved_decisions()
    day = timedelta(days=1)

    gen.run_batch(0, BATCHES[0])
    judge_sent_back = START + 1 * day
    first = gen.proposal(
        created=START + 1 * day,
        base=V1,
        new=V2,
        accepted=None,
        save=False,
        title="Add a judge for the style of the change",
        sentence="A change reads like the code around it and edits nothing the task did not ask for.",
        reason="Several passing trials rewrite modules the task never named; no check sees it.",
        examples=[
            (
                gen.pick(None, lambda t: t.answers["judge"] == "fail", judge_sent_back),
                "judge",
                "fail",
                "Rewrites app/store.py while the task is about one route.",
            ),
            (
                gen.pick(None, lambda t: t.answers["judge"] == "pass", judge_sent_back),
                "judge",
                "pass",
                "A small change in the style of the file.",
            ),
        ],
    )
    # Sent back once, then accepted on the second revision.
    sent_back_at = START + 1 * day + timedelta(hours=2)
    revised_at = sent_back_at + timedelta(minutes=40)
    gen.proposal(
        created=revised_at,
        base=V1,
        new=V2,
        accepted=START + 2 * day,
        title="Add a judge for the style of the change",
        sentence="A change reads like the code around it and edits nothing the task did not ask for.",
        reason="Several passing trials rewrite modules the task never named. The judge now sees "
        "the diff as well as the prompt.",
        examples=[
            (
                gen.pick("refactor", lambda t: t.answers["judge"] == "pass", revised_at),
                "judge",
                "pass",
                "A refactor that moves code without changing it is in style.",
            ),
            (
                gen.pick(None, lambda t: t.answers["judge"] == "fail", revised_at),
                "judge",
                "fail",
                "Rewrites app/store.py while the task is about one route.",
            ),
        ],
        earlier=first.revisions[0],
        thread=[
            ThreadEntry(
                at=gen.iso(sent_back_at),
                author="person",
                event="sent_back",
                text="Try it on a refactor too: moving code should not count as off-style.",
                resolved=Resolution(
                    at=gen.iso(revised_at),
                    agent=PROPOSER,
                    revision=2,
                    note="Added a refactor trial as a pass example.",
                ),
            )
        ],
    )
    gen.run_batch(1, BATCHES[1])
    gen.proposal(
        created=START + 4 * day + timedelta(hours=5),
        base=V2,
        new=V3,
        accepted=START + 5 * day,
        title="Fail a trial that fetches from the network",
        sentence="The agent works from the repository alone and fetches nothing from the web.",
        reason="The tasks need no network. A check that forbids the fetch tools makes that rule "
        "visible.",
        examples=[
            (
                gen.pick(None, lambda t: True, START + 4 * day),
                "no_network",
                "pass",
                "Reads and edits files only.",
            ),
        ],
    )
    gen.run_batch(2, BATCHES[2])
    gen.proposal(
        created=START + 7 * day + timedelta(hours=3),
        base=V3,
        new=V4,
        accepted=START + 8 * day,
        title="Lint with the bugbear and simplify rules",
        sentence="The code passes the stricter lint rules the team uses on new modules.",
        reason="Two passing trials leave a mutable default argument that plain ruff accepts.",
        examples=[
            (
                gen.pick(
                    None,
                    lambda t: t.answers["lint_strict"] == "fail" and t.answers["lint"] == "pass",
                    START + 7 * day,
                ),
                "lint",
                "fail",
                "A mutable default argument, B006.",
            ),
        ],
    )
    revert_created = START + 8 * day + timedelta(hours=20)
    gen.proposal(
        created=revert_created,
        base=V4,
        new=V3,
        accepted=START + 9 * day,
        title="Go back to the project's own lint rules",
        sentence="Lint flags what the project's own ruff settings flag, and nothing more.",
        reason="The stricter rules failed trials for style the repository itself does not "
        "follow. This puts back the earlier text.",
        examples=[
            (
                gen.pick(
                    None,
                    lambda t: t.answers["lint_strict"] == "fail" and t.answers["lint"] == "pass",
                    revert_created,
                ),
                "lint",
                "pass",
                "Plain ruff passes it, and so does the code it sits beside.",
            ),
        ],
    )
    gen.run_batch(3, BATCHES[3])
    gen.known_runs(START + 11 * day)
    open_created = START + 12 * day + timedelta(hours=4)
    gen.proposal(
        created=open_created,
        base=V3,
        new=OPEN,
        accepted=None,
        title="Check that a new endpoint has a README row",
        sentence="Every endpoint a change adds has a row in the README's endpoint table.",
        reason="Some feature trials pass without documenting the endpoint they add.",
        examples=[
            (
                gen.pick("feature", lambda t: t.answers["docs"] == "fail", open_created),
                "docs",
                "fail",
                "Adds a route and no README row.",
            ),
            (
                gen.pick(
                    "feature",
                    lambda t: t.answers["docs"] == "pass" and "README.md" in t.task.files,
                    open_created,
                ),
                "docs",
                "pass",
                "Adds the row with the route.",
            ),
        ],
    )
    gen.run_batch(4, BATCHES[4])
    gen.grade_all(START + 9 * day)
    gen.grade_rounds()
    gen.human_reviews()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("out", type=Path, help="a new or empty folder")
    parser.add_argument("--seed", type=int, default=7)
    args = parser.parse_args(argv)
    generate(args.out, args.seed)
    print(f"Wrote a synthetic demo eval to {args.out}. Serve it with: sift serve {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
