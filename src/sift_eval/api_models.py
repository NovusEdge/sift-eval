"""What `sift serve` answers, as types: its OpenAPI schema and the UI's types come from here.

No request runs these. A handler sends the JSON it built, and tests/test_api_models.py
compares the two, so a wrong model is a failing test and not a page that does not open.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, with_config
from typing_extensions import NotRequired, TypedDict

from sift_eval.agent_activity import AgentActivity
from sift_eval.agent_requests import AgentRequest
from sift_eval.check_answers import Evidence, ShownExample
from sift_eval.hidden_tests import HiddenTests, NothingDone
from sift_eval.kept_examples import KeptExamples
from sift_eval.known_effects import KnownEffect
from sift_eval.new_tasks import NewTask, ReferencePatch
from sift_eval.proposal_preview import Preview
from sift_eval.proposals import CardCopy, State, ThreadEntry
from sift_eval.regrading import RegradeProgress, RegradeScope

RunStatus = Literal["ok", "agent_error", "infra_error"]
GradeVerdict = Literal["pass", "fail", "uncertain", "error"]
TrialVerdict = Literal["pass", "fail", "uncertain", "error", "ungraded"]
CheckVerdict = Literal["pass", "fail", "uncertain", "error", "skipped"]
HumanVerdict = Literal["pass", "fail", "uncertain"]


class _Answer(BaseModel):
    model_config = ConfigDict(extra="forbid", serialize_by_alias=True)


# For a record that an agent, a runner or an older sift wrote. Without it, a TypedDict
# is as strict as the model it is in.
_open_record = with_config(ConfigDict(extra="ignore"))


class ErrorAnswer(_Answer):
    error: str
    code: str = Field(description="Stable, for a client to branch on. docs/api.md lists them")


class Saved(_Answer):
    saved: Literal[True]


class Removed(_Answer):
    removed: Literal[True]


class BatchName(_Answer):
    batch_id: str
    name: str | None


class PlannedCell(_Answer):
    task: str
    config: str = Field(description="Config slug")
    trials: int = Field(description="How many trials of this task and config the call runs")


class InFlightTrial(_Answer):
    trial_id: str
    task: str
    config: str = Field(description="Config slug")
    started_at: str


class BatchProgress(_Answer):
    batch_id: str
    name: str | None
    state: Literal["running", "finished", "stopped"] = Field(
        description="stopped: the run was interrupted, or it no longer refreshes its record"
    )
    planned: int = Field(description="Trials the call set out to run")
    started: int
    finished: int = Field(description="Started trials that have a run.json")
    started_at: str
    heartbeat_at: str = Field(description="When the run last wrote its record")
    ended_at: str | None
    jobs: int
    grader: str | None = Field(description="The grader `sift run --grade` named")
    cells: list[PlannedCell] = Field(description="Empty for a finished batch")
    in_flight: list[InFlightTrial] = Field(
        description="Started trials without a run.json. Empty for a finished batch"
    )


class BatchProgressList(_Answer):
    batches: list[BatchProgress] = Field(description="Newest first")


# Request bodies. Documentation only: the handlers read a body themselves, so that the
# order of the refusals and their messages stay theirs.


def _body(schema: dict[str, Any]) -> dict[str, Any]:
    return {"requestBody": {"required": True, "content": {"application/json": {"schema": schema}}}}


def _object(required: list[str], **properties: dict[str, Any]) -> dict[str, Any]:
    return _body({"type": "object", "required": required, "properties": properties})


_TEXT = {"type": "string"}
_NAMES = {"type": "array", "items": _TEXT}
_MATCH = {"type": "string", "enum": ["exact", "pattern"]}

ROUNDS_BODY = _object(
    [],
    grader={"type": "string", "description": "Default: the eval's default grader"},
    batch={"type": "string", "description": "Default: the newest"},
    judge={"type": "boolean", "description": "Ask judge checks, a model call each"},
    all={"type": "boolean", "description": "Grade every round, not only the newest five"},
    round={"type": "integer", "description": "Grade only the round with this number"},
)
BATCH_NAME_BODY = _object(
    ["name"], name={"type": ["string", "null"], "description": "Null or empty clears it"}
)
DOCUMENT_BODY = _body({"type": "object", "additionalProperties": True})
# The properties are listed because `additionalProperties: false` without them allows none.
# `canvas_file.check_canvas` holds what each card and link must be.
CANVAS_BODY = _body(
    {
        "type": "object",
        "required": ["version", "cards", "links"],
        "additionalProperties": False,
        "properties": {
            "version": {"type": "integer"},
            "cards": {"type": "array", "items": {"type": "object", "additionalProperties": True}},
            "links": {"type": "array", "items": {"type": "object", "additionalProperties": True}},
        },
    }
)
REVIEW_BODY = _object(
    ["reviewer", "verdict"],
    reviewer=_TEXT,
    verdict={"type": "string", "enum": ["pass", "fail", "uncertain"]},
    notes={"type": ["string", "null"]},
)
DECISION_BODY = _object(
    ["behaviour"],
    behaviour=_TEXT,
    match=_MATCH,
    check={**_TEXT, "description": "A decision names a check or is `ignored`"},
    ignored={"type": "boolean"},
    tasks=_NAMES,
)
REMOVAL_BODY = _object(["behaviour"], behaviour=_TEXT, match=_MATCH, tasks=_NAMES)
_DIGEST = {**_TEXT, "description": "That of the revision the person read"}
_PICKS = {"type": "array", "items": {"$ref": "#/components/schemas/Pick"}}
_TO = {**_TEXT, "description": "The id of a connected agent, to be the only one given this"}
COMMENT_BODY = _object(["text"], text=_TEXT, picks=_PICKS, to=_TO)
SEND_BACK_BODY = _object(["text", "digest"], text=_TEXT, digest=_DIGEST, picks=_PICKS, to=_TO)
ANSWER_BODY = _object(["digest"], text=_TEXT, digest=_DIGEST, picks=_PICKS)
ACCEPT_BODY = _object(
    ["digest"],
    text=_TEXT,
    digest=_DIGEST,
    picks=_PICKS,
    keep_examples={
        "type": "boolean",
        "description": "Make known runs of the examples whose outcome is right, or of the "
        "reference patch of a new task. Default: false",
    },
)
CONFIRM_BODY = _object(
    ["digest"], digest={**_TEXT, "description": "That of the known run the person read"}
)
REQUEST_BODY = _object(
    ["text"],
    text=_TEXT,
    picks=_PICKS,
    to=_TO,
    page={**_TEXT, "description": "The screen it was written on, as a path inside the eval"},
)
NEW_EVAL_BODY = _object(
    ["name", "template", "folder"],
    name=_TEXT,
    template={"type": "string", "enum": ["coding-agent", "python-agent", "blank"]},
    agent={
        "type": "string",
        "enum": ["claude", "codex", "pi", "opencode"],
        "description": "With the coding-agent template, and required with blank",
    },
    folder={**_TEXT, "description": "One of `new_eval_folders`, as the list gives it"},
    workspace={
        **_TEXT,
        "description": "With blank only: a folder (absolute or starting with ~) or a git URL, with an optional @ref",
    },
    test_command={
        **_TEXT,
        "description": "With blank only: the command that runs the repository's tests, such "
        "as pytest. It becomes the grader's first check",
    },
)
FOLDER_BODY = _object(
    ["path"],
    path={**_TEXT, "description": "Absolute, or starting with `~`, on the server's machine"},
)


# The list of evals


class ConfigPassRate(_Answer):
    suite_pass_rate: float | None
    pooled_pass_rate: float | None
    graded: int = Field(description="The trials the rates are worked out from")
    trials: int


class LeadConfig(_Answer):
    config: str
    program: str | None
    model: str | None
    pass_rate: float
    graded: int
    stale_trials: int
    batch_pass_rates: list[float] = Field(
        description="Over each of its batches, oldest first. A running batch is left out, here"
        " and in the other figures of the lead, while the eval has another batch"
    )


class WorstTask(_Answer):
    task: str
    failed: int
    graded: int


class EvalListEntry(_Answer):
    path: str
    project: str = Field(description="The folder the eval belongs to")
    name: str | None = Field(description="Null when eval.toml could not be read")
    error: str | None = Field(
        description="Why the eval cannot be served, and then every figure is null"
    )
    task_count: int | None
    trial_count: int | None
    last_run_at: str | None
    grader: str | None
    pass_rates: dict[str, ConfigPassRate] | None = Field(
        description="One entry for each config with a trial"
    )
    lead: LeadConfig | None = Field(description="Null when no trial is graded")
    worst_task: WorstTask | None = Field(
        description="The task with the highest share of failed trials, null when none failed"
    )
    tasks_failing_every_time: int | None
    open_proposals: int | None = Field(description="How many wait for the person's answer")
    guide_path: str | None = Field(description="The eval's AGENTS.md, null where it has none")
    run_script_path: str | None = Field(
        description="The run_eval.py of a python eval, null where it has none"
    )


class EvalList(_Answer):
    evals: list[EvalListEntry]
    new_eval_folders: list[str] = Field(
        description="The served folders a new eval can be created in"
    )
    can_add_folders: bool = Field(description="Whether POST /api/folders is allowed here")


class AddedFolder(_Answer):
    folder: str = Field(description="As `new_eval_folders` has it")


# What the eval's files define


class TaskDefinition(_Answer):
    name: str
    prompt: str
    tags: list[str]
    has_hidden_tests: bool


class CheckDefinition(_Answer):
    name: str
    type: str
    layer: str
    required: bool


class OutcomeDefinition(_Answer):
    name: str
    kind: Literal["wanted", "forbidden", "watched"]
    unobserved: bool
    checks: list[str]


class GraderDefinition(_Answer):
    name: str
    checks: list[CheckDefinition] = Field(description="In the order the grader runs them")
    outcomes: list[OutcomeDefinition]


class TaskIntent(_Answer):
    task: str = Field(description="The `##` heading, which can name no task of the eval")
    text: str


class Intent(_Answer):
    """intent.md in parts. Both are empty without the file."""

    shared: str = Field(description="The text for every task")
    tasks: list[TaskIntent]


class EvalDefinition(_Answer):
    name: str
    description: str
    default_config: str = Field(description="Can name a config the eval does not define")
    default_grader: str = Field(description="Can name a grader the eval does not define")
    workspace: str | None = Field(
        description="The repository eval.toml names, resolved. Null when it names none"
    )
    configs: list[str]
    tasks: list[TaskDefinition]
    graders: list[GraderDefinition]
    intent: Intent


# The report


class TrialRef(_Answer):
    config_slug: str
    task: str
    trial_id: str
    run_dir: str


class StaleTrial(TrialRef):
    stored_hash: str
    expected_hash: str


class UncertainTrial(TrialRef):
    checks: list[str] = Field(description="The checks that came back uncertain")


class CheckTally(_Answer):
    ran: int
    fail: int = Field(description="Trials the check failed, those another check errored on too")
    uncertain: int
    error: int
    failed_trials: int = Field(description="Of `fail`, the trials that were graded fail")


class CheckReport(CheckTally):
    layer: str
    tasks: dict[str, CheckTally]


class AgentSummary(_Answer):
    program: str | None
    version: str | None
    model: str | None
    trials: int


class TaskReport(_Answer):
    n: int
    c: int
    pass_rate: float | None
    pass_at_1: float | None = Field(alias="pass@1")
    pass_pow_1: float | None = Field(alias="pass^1")
    fail: int
    uncertain: int
    error: int
    infra_error: int


class ConfigCounts(_Answer):
    passed: int = Field(alias="pass")
    fail: int
    uncertain: int
    error: int
    ungraded: int
    stale: int
    no_steps: int
    agent_error: int
    infra_error: int


class PassInterval(_Answer):
    low: float
    high: float
    level: float


class PassRange(_Answer):
    low: float
    high: float


class CostRuns(_Answer):
    reported: int
    total: int


class AgentEnvironment(_Answer):
    names: list[str]
    trials: int


class ConfigReport(_Answer):
    counts: ConfigCounts
    graded_verdicts: dict[str, int]
    suite_pass_rate: float | None
    pooled_pass_rate: float | None
    pass_interval: PassInterval | None
    pass_range: PassRange | None
    pass_at_1: float | None = Field(alias="pass@1")
    pass_pow_1: float | None = Field(alias="pass^1")
    cpst_usd: float | None
    cost_runs: CostRuns
    duration_p50_ms: float | None
    duration_p95_ms: float | None
    agents: dict[str, AgentSummary] = Field(description="Keyed by agent id")
    batches: dict[str, int] = Field(description='Trials per batch id, "untracked" for none')
    experiments: dict[str, int] = Field(description='Trials per experiment, "untracked" for none')
    agent_settings: dict[str, int]
    agent_env: list[AgentEnvironment]
    read_by_an_earlier_parser: int
    hidden_tests_in_reach: int = Field(
        description="Trials of tasks with hidden tests that ran without a sandbox, where the "
        "agent could open them"
    )
    layers: dict[str, dict[str, float | None]]
    checks: dict[str, CheckReport] = Field(
        description="Without a check's results on trials an earlier required check had failed"
    )
    tasks: dict[str, TaskReport]


class Comparison(_Answer):
    a: str
    b: str
    method: str
    p_value: float
    separated: bool
    better: str | None
    tasks_compared: int
    a_higher: int
    b_higher: int


class Review(_Answer):
    reviewer: str
    verdict: HumanVerdict
    notes: str


class HumanReviewTrial(TrialRef):
    outcome: Literal["disagree", "undecided", "split"]
    sift_verdict: GradeVerdict | None
    stale: bool
    reviews: list[Review]


class HumanReviewCounts(_Answer):
    reviewed: int
    agree: int
    disagree: int
    undecided: int
    split: int
    not_compared: int


class HumanReview(_Answer):
    counts: HumanReviewCounts
    trials: list[HumanReviewTrial]


class Summary(_Answer):
    suite: str
    batch_names: dict[str, str] = Field(description="By batch id, for the batches that have one")
    grader: str
    k: int
    incomplete_dirs: int
    expected_tasks: list[str]
    tasks: list[str]
    configs: dict[str, ConfigReport]
    comparisons: list[Comparison]
    all_passed: bool
    uncertain_trials: list[UncertainTrial]
    stale_trials: list[StaleTrial]
    human_review: HumanReview


# Trials


class TrialListItem(_Answer):
    task: str
    config: str
    config_slug: str
    trial_id: str
    batch_id: str | None
    batch_name: str | None
    experiment: str | None
    agent_id: str
    status: RunStatus
    verdict: TrialVerdict
    reason: str | None = Field(
        description="Why it did not pass: the deciding check's name, or what went wrong with "
        "the run or the grader. Null for a pass and when the record says nothing"
    )
    duration_ms: int
    cost_usd: float | None
    started_at: str
    human_annotations_count: int
    record_gaps: list[str] = Field(description="How the saved record is incomplete")


class TrialList(_Answer):
    trials: list[TrialListItem]


@_open_record
class MessageEvent(TypedDict):
    type: Literal["message"]
    role: str
    content: Any
    turn: int
    # ISO 8601 in UTC. This and the other such fields are absent where the program
    # printed none.
    at: NotRequired[str]


@_open_record
class ToolCallEvent(TypedDict):
    type: Literal["tool_call"]
    id: str
    # A runner can write the trace itself, and a call that lacks either is served.
    name: NotRequired[str]
    args: NotRequired[dict[str, Any]]
    turn: int
    at: NotRequired[str]


@_open_record
class ToolResultEvent(TypedDict):
    type: Literal["tool_result"]
    id: str
    name: str
    output: Any
    is_error: NotRequired[bool]
    turn: int
    at: NotRequired[str]
    ms: Annotated[NotRequired[int], Field(description="How long the call ran")]
    exit_code: Annotated[NotRequired[int], Field(description="What a shell command returned")]


@_open_record
class UsageEvent(TypedDict):
    type: Literal["usage"]
    input_tokens: int
    output_tokens: int
    model: NotRequired[str]
    cost_usd: NotRequired[float]


@_open_record
class UnknownItemEvent(TypedDict):
    """An item of Codex's that sift does not read. No check counts it."""

    type: Literal["unknown_item"]
    id: str
    turn: int
    item: NotRequired[dict[str, Any]]


TraceEvent = MessageEvent | ToolCallEvent | ToolResultEvent | UsageEvent | UnknownItemEvent


@_open_record
class TaskSnapshot(TypedDict, total=False):
    name: str
    prompt: str
    workspace: str | None
    immutable_paths: list[str]
    overlay: str | None
    tags: list[str]
    expected: dict[str, Any]
    extra: dict[str, Any]


@_open_record
class RunAgent(TypedDict, total=False):
    program: str | None
    version: str | None
    model: str | None
    settings: str
    loaded: dict[str, Any]


@_open_record
class ChangedFiles(TypedDict, total=False):
    added: list[str]
    modified: list[str]
    deleted: list[str]


@_open_record
class RunWorkspace(TypedDict, total=False):
    source: str
    path: str
    baseline_tree_sha: str
    changed_files: ChangedFiles
    has_diff: bool
    diff_truncated: bool
    diff_capture_failed: bool
    # The lists are cut at a length; the counts are of everything.
    ignored_paths: list[str]
    ignored_paths_count: int
    uncaptured_paths: list[str]
    uncaptured_paths_count: int


@_open_record
class RunUsage(TypedDict, total=False):
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_write_tokens: int
    cost_usd: float
    cost_from: str


class RunRecord(_Answer):
    schema_version: int
    sift_version: str | None
    agent: RunAgent | None
    agent_id: str
    batch_id: str | None
    experiment: str | None
    suite: str
    suite_dir: str | None
    task: str
    config: str
    config_slug: str
    model: str | None
    trial_id: str
    started_at: str
    finished_at: str
    duration_ms: int
    status: RunStatus
    exit_code: int | None
    timed_out: bool
    error: str | None
    usage: RunUsage | None
    workspace: RunWorkspace | None
    task_snapshot: TaskSnapshot = Field(description="Empty on a record saved without one")
    config_snapshot: dict[str, Any]
    warnings: list[str]
    in_sandbox: bool | None = Field(description="Null on a trial from before it was recorded")
    hidden_tests_in_reach: bool = Field(
        description="The task has hidden tests and the agent ran without a sandbox, so it could "
        "open them. Not whether it did"
    )
    env_kept_out: list[str]
    agent_env: list[str] | None
    trace_written_by: str | None
    trace_from: dict[str, Any] | None


@_open_record
class CheckSettings(TypedDict):
    name: str
    type: str
    layer: str
    required: bool
    needs_workspace: bool
    use_sandbox: bool
    timeout_secs: float
    config: dict[str, Any]
    outcome: NotRequired[str]


@_open_record
class GraderSettings(TypedDict):
    name: str
    checks: list[CheckSettings]


@_open_record
class HashInputs(TypedDict, total=False):
    grader: GraderSettings
    sift_version: str
    exec_scripts: dict[str, str]
    overlay_files: dict[str, str]
    task: Annotated[TaskSnapshot, Field(description="The fields of the task the checks read")]


class CheckResult(TypedDict):
    name: str
    type: str
    layer: str
    verdict: CheckVerdict
    counted: Annotated[
        bool, Field(description="False when an earlier required check had failed the trial")
    ]
    score: float | None
    metrics: dict[str, Any]
    notes: str
    details: dict[str, Any]
    assumptions: NotRequired[list[dict[str, Any]]]


class GradeRecord(_Answer):
    schema_version: int
    grader: str
    grader_hash: str
    hash_inputs: HashInputs = Field(description="Empty on a grade saved without them")
    verdict: GradeVerdict
    graded_verdict: dict[str, Any] | None
    graded_at: str
    run_status: RunStatus
    checks: list[CheckResult]
    checker_errors: list[str]


class HumanAnnotation(_Answer):
    reviewer: str
    verdict: HumanVerdict
    notes: str
    annotated_at: str


class TrialDetail(_Answer):
    run: RunRecord
    batch_name: str | None
    grade: GradeRecord | None
    stale: bool = Field(description="The grader has changed since this trial was graded")
    diff: str = Field(description="Empty when no diff was captured")
    output: str
    stderr: str
    trace: list[TraceEvent]
    human_annotations: dict[str, HumanAnnotation] = Field(description="Keyed by reviewer")


# Decisions, and the behaviours none of them covers


# An answer of its own too, so it carries its own strictness.
@with_config(ConfigDict(extra="forbid"))
class Decision(TypedDict):
    behaviour: str
    match: Literal["exact", "pattern"]
    check: NotRequired[str]
    ignored: NotRequired[Literal[True]]
    tasks: NotRequired[list[str]]
    decided_at: NotRequired[str]


class CoveringDecision(Decision):
    source: Literal["file", "saved"]


class ListedDecision(CoveringDecision):
    stale: bool


class KnownRunEntry(_Answer):
    task: str
    name: str
    why: str = Field(description="How the right answer is known")
    verdict: Literal["pass", "fail"] | None = Field(
        description="What the whole trial has to be graded. Null when only checks are named"
    )
    checks: dict[str, Literal["pass", "fail"]] = Field(
        description="What single checks have to answer"
    )
    grader: str | None = Field(description="The one grader it is about. Null for any")
    suggested: bool = Field(description="No person has confirmed it, so it fails nothing yet")
    has_steps: bool = Field(description="False for a run made from a patch")


class KnownRunDetail(KnownRunEntry):
    digest: str | None = Field(
        description="Of its files, to confirm it with. Null when one cannot be read"
    )
    diff: str
    output: str


class KnownRunList(_Answer):
    runs: list[KnownRunEntry]
    unreadable: list[str] = Field(description="What is wrong with each file that holds no run")


class DecisionList(_Answer):
    grader: str
    decisions_file: str
    saved_decisions_file: str
    decisions: list[ListedDecision]


class CoveredBehaviour(_Answer):
    task: str
    behaviour: str
    trials: int


class DecisionCoverage(_Answer):
    covered: list[CoveredBehaviour]


class UndecidedRow(TypedDict):
    behaviour: str
    trials: int
    verdicts: NotRequired[dict[str, int]]


class DecidedRow(UndecidedRow):
    decisions: list[CoveringDecision]


class UndecidedTask(TypedDict):
    trials: int
    verdicts: NotRequired[dict[str, int]]
    undecided: list[UndecidedRow]
    decided: NotRequired[list[DecidedRow]]


class StaleDecision(_Answer):
    behaviour: str
    check: str | None
    gone: str = Field(description='What the eval no longer has, such as "check no_network"')
    tasks: list[str]


class UndecidedReport(_Answer):
    suite: str
    grader: str
    decisions_file: str
    tasks: dict[str, UndecidedTask]
    incomplete_dirs: int
    unused_decisions: list[str] | None = Field(
        description="Null under a filter, where a decision can look unused while others use it"
    )
    stale_decisions: list[StaleDecision]
    custom_ignore_globs: list[str]


class EvidenceCall(_Answer):
    name: str
    turn: int | None
    args_json: str = Field(description="Does not parse when `truncated`")
    truncated: bool


class EvidenceDiff(_Answer):
    lines: list[str]
    truncated: bool
    added: int
    removed: int
    binary: bool
    renamed_from: str | None


class EvidenceTrial(TypedDict):
    config_slug: str
    trial_id: str
    started_at: str
    verdict: TrialVerdict
    record_gaps: list[str]
    call_count: NotRequired[int]
    calls: NotRequired[list[EvidenceCall]]
    diff: NotRequired[EvidenceDiff | None]


class BehaviourEvidence(_Answer):
    task: str
    behaviour: str
    grader: str
    trial_count: int = Field(description="Every trial that shows it. `trials` has the newest")
    trials: list[EvidenceTrial]


# Proposals

_TITLE = "What the change does. Null in a proposal from before there were titles"


class ProposalEntry(_Answer):
    id: str
    created_at: str
    agent: str
    state: State
    title: str | None = Field(description=_TITLE)
    reason: str
    paths: list[str]
    new_task: str | None = Field(description="The task it adds. Null for any other change")
    revisions: int
    updated_at: str = Field(description="When its last revision, comment or answer came")
    compared: int = Field(description="Saved trials that the preview covers")
    verdict_changes: int | None = Field(description="Null when no preview was possible")
    pass_to_fail: int = Field(description="Of the verdict changes")
    fail_to_pass: int = Field(description="Of the verdict changes")
    signs: int = Field(
        description="How many lines the last revision has in look_at, and known runs it breaks "
        "whose right answer a person confirmed"
    )
    answer_text: str | None = Field(
        description="What was written with the answer that gave it its state. Null while it is "
        "open, and when nothing was written"
    )
    cards: list[CardCopy] = Field(
        description="The canvas cards its last revision answers, with their words as they were"
    )
    revised_at: str = Field(description="When its last revision came")
    stages: list[str] = Field(
        description="The canvas stages its last revision changes: `tasks`, or `check <name>`"
    )
    nothing_done: Literal["fails", "passes", "not_known"] | None = Field(
        description="What a trial in which the agent did nothing gives under hidden tests or a "
        "new task. Null before a try, and for a grader change"
    )
    reference: Literal["passes", "fails", "not_known"] | None = Field(
        description="What a new task's reference patch gives. Null before a try, and otherwise"
    )
    known_broken: int = Field(description="Confirmed known runs the last revision breaks")


class ProposalList(_Answer):
    proposals: list[ProposalEntry]
    unreadable: list[str] = Field(description="What is wrong with each file that holds none")


class AgentRequestList(_Answer):
    requests: list[AgentRequest] = Field(description="Newest first")
    unreadable: list[str] = Field(description="What is wrong with each file that holds none")


class ShownFileChange(_Answer):
    path: str
    diff: str = Field(description="Unified, with the whole file as context")


class ShownRevision(_Answer):
    digest: str = Field(description="What an answer names, so that it is one to this text")
    created_at: str
    agent: str
    agent_id: str | None = Field(
        default=None,
        description="The session that sent it, as GET /api/agents names it. Null in an old file"
    )
    sentence: str | None = Field(
        description="What the person said a good result is, which the change is for"
    )
    sentence_in_intent: bool | None = Field(
        description="Whether intent.md holds the sentence now. Null without one"
    )
    adds_sentence_to_intent: bool = Field(
        description="Whether the revision changes intent.md so that it holds the sentence"
    )
    title: str | None = Field(description=_TITLE)
    reason: str
    hidden_tests: HiddenTests | None = Field(
        description="The task whose hidden tests the files are, and the grader that runs them. "
        "Null when the first file is a grader or a task"
    )
    new_task: NewTask | None = Field(
        description="The task that the files add, its grader and its reference patch. The "
        "first file is the task's, the others are its hidden tests. Null for any other change"
    )
    files: list[ShownFileChange]
    cards: list[CardCopy] = Field(
        description="The canvas cards it answers, with their words as they were"
    )
    preview: Preview
    examples: list[ShownExample] = Field(
        description="Trials the agent named, then those that only earlier revisions named"
    )
    evidence: Evidence
    known: list[KnownEffect] = Field(
        description="What the change does to each of the eval's known runs. Empty in a "
        "proposal from before there were known runs"
    )
    look_at: list[str] = Field(
        description="What in the examples and counts points to a wrong check, a line each"
    )


class ShownTryout(_Answer):
    trials: int = Field(
        description="The examples, those sift picked, the known runs with effect not_known, and "
        "for hidden tests or a new task the trial in which nothing was done, and for a new task "
        "its reference patch"
    )
    remaining: int
    allowed_at: str | None = Field(
        description="Null until the person allows the last revision to be tried"
    )
    nothing_done: NothingDone | None = Field(
        description="What proposed hidden tests or a new task say of a trial in which the agent "
        "did nothing. Null before it was tried, and for a change of a grader"
    )
    reference: ReferencePatch | None = Field(
        description="What the grader says of a new task's reference patch. Null before it was "
        "tried, and for any other change"
    )


class ProposalDetail(_Answer):
    id: str
    created_at: str
    agent: str
    state: State
    grader: str | None = Field(
        description="The name of the grader it changes, as sift grade -g takes it. Null when "
        "the grader is gone or does not load"
    )
    revisions: list[ShownRevision]
    thread: list[ThreadEntry]
    outdated: list[str] = Field(
        description="Files that changed since. Accepting is refused until a new revision"
    )
    why_not_acceptable: str | None = Field(
        description="What accept would be refused for now, while the proposal is open"
    )
    tryout: ShownTryout | None = Field(
        description="Trying the last revision before it is accepted, which runs the commands "
        "and judges in regrade_scope. Null when each of its checks was run already"
    )
    regrade_scope: RegradeScope | None = Field(
        description="What grading again would take. Null once answered with no, and once "
        "the grader changed again"
    )
    regrade_progress: RegradeProgress | None = Field(
        description="Null until the agent has started the regrade"
    )
    kept_examples: KeptExamples | None = Field(
        description="The known runs made of the examples or of a new task's reference patch. "
        "Null unless it was accepted with keep_examples"
    )


# Agents, and what changed


class StartedTurn(_Answer):
    eval_path: str
    running: bool
    failure: str | None = Field(
        description="Why the last turn left the person without an answer. sift starts no "
        "other turn for the same messages"
    )


class StartedAgentState(_Answer):
    program: str
    model: str
    turns: list[StartedTurn] = Field(description="Only evals with a turn that runs or failed")


class AgentList(_Answer):
    agents: list[AgentActivity] = Field(description="The one that acted last comes first")
    started: StartedAgentState | None = Field(
        description="The agent that sift starts itself when nobody takes a message, where "
        "the person chose one"
    )


class Change(_Answer):
    changed: list[Literal["agents", "proposals", "batches", "trials"]]
